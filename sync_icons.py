"""Sync SWTOR ability icons and game catalog from SwtorSim + dedicatedswtorsextractor.

Copies the unique game icon PNGs from `SwtorSim/data/extractor/live/icons` into
`icons/game/` (preserving original game filenames so abilities that share a display
name across classes—like Stealth, Guard, Diversion—never collide), merges all
Imperial <-> Republic mirrors into `ability_map.json`, and builds `game_catalog.json`
mapping each of the 48 disciplines' abilities directly to their exact icon PNG.

Usage:
    python sync_icons.py                   # Live (default)
    python sync_icons.py --env pts         # PTS
    python sync_icons.py --overwrite
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_DEST_DIR = PROJECT_DIR / "icons" / "game"
DEFAULT_ABILITY_MAP = PROJECT_DIR / "ability_map.json"
DEFAULT_CATALOG_PATH = PROJECT_DIR / "game_catalog.json"


def default_paths_for_env(env: str) -> dict[str, Path]:
    swtor_env_dir = PROJECT_DIR.parent / "SwtorSim" / "data" / "extractor" / env
    ext_root = PROJECT_DIR.parent / "dedicatedswtorsextractor" / "data"
    csv_path = ext_root / f"extracted_{env}" / "ability_data.csv"
    if env == "live" and not csv_path.is_file():
        legacy_csv = ext_root / "extracted" / "ability_data.csv"
        if legacy_csv.is_file():
            csv_path = legacy_csv
    return {
        "icons_src": swtor_env_dir / "icons",
        "csv": csv_path,
        "disciplines_dir": swtor_env_dir / "disciplines",
        "gear_json": swtor_env_dir / "gear_abilities_talents.json",
    }

IMP_CLASSES = {
    "sith_inquisitor": "Inquisitor",
    "sith_warrior": "Warrior",
    "agent": "Agent",
    "bounty_hunter": "BountyHunter",
}
PUB_CLASSES = {
    "jedi_consular": "Consular",
    "jedi_knight": "Knight",
    "smuggler": "Smuggler",
    "trooper": "Trooper",
}

COMBAT_STYLE_META: dict[str, tuple[str, str, set[str]]] = {
    "assassin": ("imp", "inq_con", {"sin_shad"}),
    "shadow": ("pub", "inq_con", {"sin_shad"}),
    "sorcerer": ("imp", "inq_con", {"sorc_sage"}),
    "sage": ("pub", "inq_con", {"sorc_sage"}),
    "juggernaut": ("imp", "war_kni", {"jug_guar", "jug_gua"}),
    "guardian": ("pub", "war_kni", {"jug_guar", "jug_gua"}),
    "marauder": ("imp", "war_kni", {"mar_sen"}),
    "sentinel": ("pub", "war_kni", {"mar_sen"}),
    "operative": ("imp", "age_smu", {"op_sco", "ope_sco"}),
    "scoundrel": ("pub", "age_smu", {"op_sco", "ope_sco"}),
    "sniper": ("imp", "age_smu", {"sni_gun"}),
    "gunslinger": ("pub", "age_smu", {"sni_gun"}),
    "mercenary": ("imp", "bou_tro", {"merc_com", "mer_com"}),
    "commando": ("pub", "bou_tro", {"merc_com", "mer_com"}),
    "powertech": ("imp", "bou_tro", {"pow_vang", "powertech"}),
    "specialist": ("pub", "bou_tro", {"pow_vang", "powertech"}),
}


def norm_key(text: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]", "", text).lower()


def classify_fqn(fqn: str) -> tuple[str, str]:
    parts = fqn.strip().lower().split(".")
    if len(parts) < 2:
        return "", ""
    seg = parts[1]
    if seg in IMP_CLASSES:
        return "Imp", IMP_CLASSES[seg]
    if seg in PUB_CLASSES:
        return "Pub", PUB_CLASSES[seg]
    if seg == "flurry" and len(parts) >= 3:
        sub = parts[2]
        if sub in IMP_CLASSES:
            return "Imp", IMP_CLASSES[sub]
        if sub in PUB_CLASSES:
            return "Pub", PUB_CLASSES[sub]
    return "", ""


def ability_name_to_map_key(name: str) -> str:
    cleaned = name.strip().lower().replace("\u2019", "'")
    return re.sub(r"[^a-z0-9'-]+", "_", cleaned).strip("_")


def sync_unique_game_icons(icons_src: Path, dest_dir: Path, overwrite: bool) -> dict[str, str]:
    """Copy all unique game PNGs into icons/game/ and return {lowercase_stem: rel_url}."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    copied = 0
    skipped = 0

    for entry in sorted(icons_src.iterdir()):
        if not entry.is_file() or entry.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
            continue
        dst = dest_dir / entry.name
        if dst.exists() and not overwrite:
            skipped += 1
        else:
            shutil.copy2(entry, dst)
            copied += 1

    # Build stem_to_url from actual filenames in dest_dir so casing always matches
    # what is on disk / tracked in git (prevents 404s on case-sensitive hosts).
    stem_to_url: dict[str, str] = {}
    for entry in sorted(dest_dir.iterdir()):
        if entry.is_file() and entry.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
            stem_to_url[entry.stem.lower()] = f"icons/game/{entry.name}"

    print(f"Unique game icons synced into icons/game/: {copied} copied, {skipped} preserved ({len(stem_to_url)} total)")
    return stem_to_url


def update_ability_map(rows: list[dict[str, str]], map_path: Path) -> tuple[int, int]:
    existing_data: dict = {"ability_map": {}}
    if map_path.exists():
        with map_path.open("r", encoding="utf-8") as f:
            existing_data = json.load(f)

    ability_map: dict[str, str] = existing_data.setdefault("ability_map", {})
    before_count = len(ability_map)
    by_fqn = {(r.get("fqn") or "").strip(): r for r in rows}

    ordered_rows = sorted(
        rows,
        key=lambda r: (r.get("is_passive") or "").strip().lower() == "true",
    )

    for row in ordered_rows:
        fqn = (row.get("fqn") or "").strip()
        mirror_fqn = (row.get("mirror_fqn") or "").strip()
        if not fqn or not mirror_fqn or mirror_fqn not in by_fqn:
            continue
        faction, _ = classify_fqn(fqn)
        if faction != "Imp":
            continue
        mirror_row = by_fqn[mirror_fqn]
        mirror_faction, _ = classify_fqn(mirror_fqn)
        if mirror_faction != "Pub":
            continue
        imp_name = (row.get("name") or "").strip()
        pub_name = (mirror_row.get("name") or "").strip()
        if not imp_name or not pub_name:
            continue
        imp_key = ability_name_to_map_key(imp_name)
        pub_key = ability_name_to_map_key(pub_name)
        if imp_key and pub_key and imp_key not in ability_map:
            ability_map[imp_key] = pub_key

    with map_path.open("w", encoding="utf-8") as f:
        json.dump(existing_data, f, indent=4, ensure_ascii=False)

    return before_count, len(ability_map)


def build_game_catalog(
    rows: list[dict[str, str]],
    stem_to_url: dict[str, str],
    disciplines_dir: Path,
    gear_path: Path,
    catalog_path: Path,
) -> dict:
    by_fqn = {(r.get("fqn") or "").strip(): r for r in rows}

    def icon_url_for_row(row: dict[str, str]) -> str:
        icon_stem = (row.get("icon") or "").strip().lower()
        return stem_to_url.get(icon_stem, "")

    # Build fallback icon_index by faction (active abilities win over passives)
    icon_index: dict[str, dict[str, str]] = {"imp": {}, "pub": {}, "shared": {}}
    ordered_rows = sorted(
        rows,
        key=lambda r: (
            (r.get("is_passive") or "").strip().lower() == "true",
            (r.get("fqn") or "").strip().lower().startswith("tal."),
        ),
    )
    for r in ordered_rows:
        name = (r.get("name") or "").strip()
        url = icon_url_for_row(r)
        if not name or not url:
            continue
        nk = norm_key(name)
        if not nk:
            continue
        fac, _ = classify_fqn(r.get("fqn") or "")
        bucket = fac.lower() if fac else "shared"
        icon_index[bucket].setdefault(nk, url)

    # Load tacticals & implants
    gear_data: dict[str, str] = {}
    if gear_path.is_file():
        gear_data = json.loads(gear_path.read_text(encoding="utf-8"))

    tactical_entries: list[tuple[str, str]] = []
    implant_entries: list[tuple[str, str]] = []
    for raw_name, fqn in sorted(gear_data.items()):
        if ".tactical." in fqn:
            tactical_entries.append((raw_name, fqn))
        elif ".legendary." in fqn:
            clean_name = re.sub(r"\s+Package$", "", raw_name).strip()
            implant_entries.append((clean_name, fqn))

    def filter_gear_for_style(
        entries: list[tuple[str, str]], origin_tag: str, style_tags: set[str]
    ) -> list[str]:
        specific: list[str] = []
        generic: list[str] = []
        alt_origin = "bh_tr" if origin_tag == "bou_tro" else origin_tag
        for name, fqn in entries:
            parts = set(fqn.lower().split("."))
            if parts & style_tags:
                specific.append(name)
            elif "generic" in parts:
                generic.append(name)
            elif (origin_tag in parts or alt_origin in parts) and not any(
                tag in parts
                for _, _, other_tags in COMBAT_STYLE_META.values()
                for tag in other_tags
                if tag not in style_tags
            ):
                specific.append(name)
        seen: set[str] = set()
        result: list[str] = []
        for item in sorted(specific) + sorted(generic):
            if item not in seen:
                seen.add(item)
                result.append(item)
        return result

    disciplines_list: list[dict] = []
    if disciplines_dir.is_dir():
        for style_dir in sorted(disciplines_dir.iterdir()):
            if not style_dir.is_dir():
                continue
            style_key = style_dir.name.lower()
            faction, origin_tag, style_tags = COMBAT_STYLE_META.get(
                style_key, ("imp", "", set())
            )
            style_tacticals = filter_gear_for_style(tactical_entries, origin_tag, style_tags)
            style_implants = filter_gear_for_style(implant_entries, origin_tag, style_tags)

            for disc_file in sorted(style_dir.glob("*.json")):
                disc_data = json.loads(disc_file.read_text(encoding="utf-8"))
                class_name = (disc_data.get("tab_name") or style_key.title()).strip()
                spec_name = (disc_data.get("package_name") or disc_file.stem.replace("_", " ").title()).strip()

                seen_abls: set[str] = set()
                abilities: list[dict] = []

                def add_ability_fqn(fqn: str, from_tree: bool = False) -> None:
                    if not fqn or fqn.strip().lower().startswith("tal."):
                        return
                    r = by_fqn.get(fqn)
                    if not r:
                        return
                    if (r.get("is_passive") or "").strip().lower() == "true":
                        return
                    name = (r.get("name") or "").strip()
                    if not name:
                        return
                    nk = norm_key(name)
                    if nk in seen_abls:
                        return
                    seen_abls.add(nk)
                    gcd_val = (r.get("ablGlobalCooldownTime") or "").strip()
                    off_gcd = gcd_val in ("", "0", "0.0")
                    abilities.append(
                        {
                            "name": name,
                            "key": name.replace(" ", "_"),
                            "off_gcd": off_gcd,
                            "from_tree": from_tree,
                            "icon_url": icon_url_for_row(r),
                        }
                    )

                for fqn in disc_data.get("active_abilities", []):
                    add_ability_fqn(fqn, from_tree=False)

                skill_tree: list[dict] = []
                raw_tree = disc_data.get("skill_tree", {})
                for lvl_str in sorted(raw_tree.keys(), key=lambda s: int(s) if s.isdigit() else 0):
                    lvl_num = int(lvl_str) if lvl_str.isdigit() else lvl_str
                    choices_list: list[dict] = []
                    slots = raw_tree[lvl_str]
                    for slot_key in sorted(slots.keys(), key=lambda s: int(s) if s.isdigit() else 0):
                        fqns = slots[slot_key]
                        if not fqns:
                            continue
                        primary_fqn = fqns[0]
                        add_ability_fqn(primary_fqn, from_tree=True)
                        r = by_fqn.get(primary_fqn)
                        if r and (r.get("name") or "").strip():
                            choices_list.append(
                                {
                                    "name": r["name"].strip(),
                                    "icon_url": icon_url_for_row(r),
                                }
                            )
                    if choices_list:
                        skill_tree.append({"level": lvl_num, "choices": choices_list})

                abilities.sort(key=lambda a: (a["off_gcd"], a["name"].lower()))

                disciplines_list.append(
                    {
                        "id": f"{style_key}/{disc_file.stem}",
                        "class_key": style_key,
                        "class_name": class_name,
                        "spec_name": spec_name,
                        "display_name": f"{spec_name} {class_name}",
                        "faction": faction,
                        "abilities": abilities,
                        "skill_tree": skill_tree,
                        "tacticals": style_tacticals,
                        "implants": style_implants,
                    }
                )

    disciplines_list.sort(key=lambda d: (d["faction"], d["class_name"], d["spec_name"]))

    catalog = {
        "disciplines": disciplines_list,
        "all_tacticals": sorted({name for name, _ in tactical_entries}),
        "all_implants": sorted({name for name, _ in implant_entries}),
        "icon_index": icon_index,
    }
    catalog_path.write_text(
        json.dumps(catalog, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return catalog


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sync unique SWTOR game icons and generate game_catalog.json."
    )
    parser.add_argument(
        "--env",
        choices=("live", "pts"),
        default="live",
        help="SWTOR environment to sync from (default: live).",
    )
    parser.add_argument("--icons-src", type=Path, default=None)
    parser.add_argument("--csv", type=Path, default=None)
    parser.add_argument("--dest", type=Path, default=DEFAULT_DEST_DIR)
    parser.add_argument("--ability-map", type=Path, default=DEFAULT_ABILITY_MAP)
    parser.add_argument("--disciplines-dir", type=Path, default=None)
    parser.add_argument("--gear-json", type=Path, default=None)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG_PATH)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--skip-ability-map", action="store_true")
    args = parser.parse_args()

    defaults = default_paths_for_env(args.env)
    icons_src = args.icons_src or defaults["icons_src"]
    csv_path = args.csv or defaults["csv"]
    disciplines_dir = args.disciplines_dir or defaults["disciplines_dir"]
    gear_json = args.gear_json or defaults["gear_json"]

    print(f"Syncing from {args.env.upper()} data...")
    if not icons_src.is_dir():
        raise SystemExit(f"Source icons folder not found: {icons_src}")
    if not csv_path.is_file():
        raise SystemExit(f"CSV file not found: {csv_path}")

    stem_to_url = sync_unique_game_icons(icons_src, args.dest, args.overwrite)

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    if not args.skip_ability_map:
        before, after = update_ability_map(rows, args.ability_map)
        print(f"Ability map updated: {before} -> {after} entries (+{after - before})")

    if disciplines_dir.is_dir():
        catalog = build_game_catalog(
            rows=rows,
            stem_to_url=stem_to_url,
            disciplines_dir=disciplines_dir,
            gear_path=gear_json,
            catalog_path=args.catalog,
        )
        print(
            f"Game catalog generated: {len(catalog['disciplines'])} disciplines, "
            f"{len(catalog['all_tacticals'])} tacticals, {len(catalog['all_implants'])} implants"
        )


if __name__ == "__main__":
    main()
