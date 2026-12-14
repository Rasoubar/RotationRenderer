"""Sync and rename SWTOR ability icons from SwtorSim + dedicatedswtorsextractor.

Reads `ability_data.csv` (from dedicatedswtorsextractor) and copies matching PNGs
from `SwtorSim/data/extractor/live/icons` into RotationRenderer's `icons/` layout:
  - icons/Imp/   (Sith Inquisitor, Sith Warrior, Imperial Agent, Bounty Hunter)
  - icons/Pub/   (Jedi Consular, Jedi Knight, Smuggler, Trooper)
  - icons/       (Shared / neutral abilities, items, legacy)

Also merges all Imperial <-> Republic ability mirrors into `ability_map.json`.

Usage:
    python sync_icons.py
    python sync_icons.py --overwrite
    python sync_icons.py --icons-src "C:\\path\\to\\icons" --csv "C:\\path\\to\\ability_data.csv"
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
from collections import defaultdict
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_ICONS_SRC = PROJECT_DIR.parent / "SwtorSim" / "data" / "extractor" / "live" / "icons"
DEFAULT_CSV_PATH = (
    PROJECT_DIR.parent
    / "dedicatedswtorsextractor"
    / "data"
    / "extracted_live"
    / "ability_data.csv"
)
DEFAULT_DEST_DIR = PROJECT_DIR / "icons"
DEFAULT_ABILITY_MAP = PROJECT_DIR / "ability_map.json"
DEFAULT_DISCIPLINES_DIR = (
    PROJECT_DIR.parent / "SwtorSim" / "data" / "extractor" / "live" / "disciplines"
)
DEFAULT_GEAR_PATH = (
    PROJECT_DIR.parent
    / "SwtorSim"
    / "data"
    / "extractor"
    / "live"
    / "gear_abilities_talents.json"
)
DEFAULT_CATALOG_PATH = PROJECT_DIR / "game_catalog.json"

COMBAT_STYLE_META: dict[str, tuple[str, str, set[str]]] = {
    # folder_name: (faction, origin_tag, style_tags_in_gear_fqn)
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


def classify_fqn(fqn: str) -> tuple[str, str]:
    """Return (faction_subdir, class_label) for an ability FQN.

    faction_subdir is 'Imp', 'Pub', or '' (shared root).
    """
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


def ability_name_to_stem(name: str) -> str:
    """Convert an ability display name into a clean PascalCase filename stem."""
    cleaned = name.replace("'", "").replace("\u2019", "")
    tokens = [t for t in re.split(r"[^a-zA-Z0-9]+", cleaned) if t]
    return "".join(t[0].upper() + t[1:] for t in tokens)


def ability_name_to_map_key(name: str) -> str:
    """Convert an ability display name into the snake_case key used by ability_map.json."""
    cleaned = name.strip().lower().replace("\u2019", "'")
    return re.sub(r"[^a-z0-9'-]+", "_", cleaned).strip("_")


def load_source_icons(icons_src: Path) -> dict[str, Path]:
    """Index all source PNGs by lowercase stem."""
    index: dict[str, Path] = {}
    for entry in icons_src.iterdir():
        if entry.is_file() and entry.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
            index[entry.stem.lower()] = entry
    return index


def copy_icon(src: Path, dst: Path, overwrite: bool) -> str:
    """Copy icon to destination. Returns 'copied', 'skipped', or 'unchanged'."""
    if dst.exists() and not overwrite:
        return "skipped"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return "copied"


def sync_icons(
    icons_src: Path,
    csv_path: Path,
    dest_dir: Path,
    overwrite: bool = False,
) -> tuple[list[dict[str, str]], dict[str, int]]:
    """Copy and rename ability icons into dest_dir/{Imp,Pub,}."""
    source_icons = load_source_icons(icons_src)

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    # Group valid rows by (faction_subdir, stem)
    grouped: dict[tuple[str, str], list[tuple[bool, str, Path]]] = defaultdict(list)
    missing_icon_rows = 0

    for row in rows:
        name = (row.get("name") or "").strip()
        icon_key = (row.get("icon") or "").strip().lower()
        fqn = (row.get("fqn") or "").strip()
        if not name or not icon_key:
            continue

        src_path = source_icons.get(icon_key)
        if not src_path:
            missing_icon_rows += 1
            continue

        stem = ability_name_to_stem(name)
        if not stem:
            continue

        faction, cls_label = classify_fqn(fqn)
        is_passive = (row.get("is_passive") or "").strip().lower() == "true"
        grouped[(faction, stem)].append((is_passive, cls_label, src_path))

    stats = {
        "copied": 0,
        "skipped": 0,
        "aliases_copied": 0,
        "missing_source": missing_icon_rows,
        "total_groups": len(grouped),
    }

    for (faction, stem), candidates in sorted(grouped.items()):
        # Active abilities always take priority over passives
        candidates.sort(key=lambda item: (item[0], item[1]))
        primary_is_passive, _, primary_src = candidates[0]

        target_dir = dest_dir / faction if faction else dest_dir
        primary_dst = target_dir / f"{stem}{primary_src.suffix.lower()}"
        res = copy_icon(primary_src, primary_dst, overwrite=overwrite)
        stats[res] += 1

        # If multiple active abilities in the same faction share a name but have
        # distinct icons across classes (e.g. Guard, Stealth), also write
        # class-qualified aliases like Guard_Inquisitor.png / Guard_BountyHunter.png.
        active_candidates = [c for c in candidates if not c[0] and c[1]]
        distinct_active_srcs = {c[2].name.lower() for c in active_candidates}
        if not primary_is_passive and len(distinct_active_srcs) > 1:
            seen_classes: set[str] = set()
            for _, cls_label, src_path in active_candidates:
                if cls_label in seen_classes:
                    continue
                seen_classes.add(cls_label)
                alias_dst = target_dir / f"{stem}_{cls_label}{src_path.suffix.lower()}"
                alias_res = copy_icon(src_path, alias_dst, overwrite=overwrite)
                if alias_res == "copied":
                    stats["aliases_copied"] += 1

    return rows, stats


def update_ability_map(rows: list[dict[str, str]], map_path: Path) -> tuple[int, int]:
    """Merge all Imperial <-> Republic mirror pairs from CSV into ability_map.json."""
    existing_data: dict = {"ability_map": {}}
    if map_path.exists():
        with map_path.open("r", encoding="utf-8") as f:
            existing_data = json.load(f)

    ability_map: dict[str, str] = existing_data.setdefault("ability_map", {})
    before_count = len(ability_map)

    by_fqn = {(r.get("fqn") or "").strip(): r for r in rows}

    # Process active abilities first, then passives so active names win on collision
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
    disciplines_dir: Path,
    gear_path: Path,
    dest_dir: Path,
    catalog_path: Path,
) -> dict:
    """Build game_catalog.json with all classes, disciplines, abilities, skill trees, tacticals, and implants."""
    by_fqn = {(r.get("fqn") or "").strip(): r for r in rows}

    # Build quick lookup of existing icon files in icons/{Imp,Pub,}
    icon_lookup: dict[str, dict[str, str]] = {"imp": {}, "pub": {}, "": {}}
    for fac_key, subdir in [("", dest_dir), ("imp", dest_dir / "Imp"), ("pub", dest_dir / "Pub")]:
        if subdir.is_dir():
            for entry in subdir.iterdir():
                if entry.is_file() and entry.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
                    norm = re.sub(r"[^a-zA-Z0-9]", "", entry.stem).lower()
                    rel = f"icons/{subdir.name}/{entry.name}" if fac_key else f"icons/{entry.name}"
                    icon_lookup[fac_key][norm] = rel

    def find_icon_url(ability_name: str, faction: str, class_label: str = "") -> str:
        if class_label:
            norm_cls = re.sub(r"[^a-zA-Z0-9]", "", f"{ability_name}_{class_label}").lower()
            hit = icon_lookup.get(faction, {}).get(norm_cls)
            if hit:
                return hit
        norm = re.sub(r"[^a-zA-Z0-9]", "", ability_name).lower()
        return icon_lookup.get(faction, {}).get(norm) or icon_lookup[""].get(norm, "")

    # Load tacticals & implants from gear_abilities_talents.json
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
        # Preserve order: style-specific first, then generic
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

                # Collect active abilities from active_abilities + active skill_tree choices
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
                    norm = re.sub(r"[^a-zA-Z0-9]", "", name).lower()
                    if norm in seen_abls:
                        return
                    seen_abls.add(norm)
                    gcd_val = (r.get("ablGlobalCooldownTime") or "").strip()
                    off_gcd = gcd_val in ("", "0", "0.0")
                    _, cls_label = classify_fqn(fqn)
                    abilities.append(
                        {
                            "name": name,
                            "key": name.replace(" ", "_"),
                            "off_gcd": off_gcd,
                            "from_tree": from_tree,
                            "icon_url": find_icon_url(name, faction, cls_label),
                        }
                    )

                for fqn in disc_data.get("active_abilities", []):
                    add_ability_fqn(fqn, from_tree=False)

                # Skill tree choices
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
                            cname = r["name"].strip()
                            choices_list.append(
                                {
                                    "name": cname,
                                    "icon_url": find_icon_url(cname, faction),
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
        "icon_index": {
            "imp": icon_lookup["imp"],
            "pub": icon_lookup["pub"],
            "shared": icon_lookup[""],
        },
    }
    catalog_path.write_text(
        json.dumps(catalog, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return catalog


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sync and rename SWTOR ability icons into RotationRenderer."
    )
    parser.add_argument(
        "--icons-src",
        type=Path,
        default=DEFAULT_ICONS_SRC,
        help=f"Source icons directory (default: {DEFAULT_ICONS_SRC})",
    )
    parser.add_argument(
        "--csv",
        type=Path,
        default=DEFAULT_CSV_PATH,
        help=f"Path to ability_data.csv (default: {DEFAULT_CSV_PATH})",
    )
    parser.add_argument(
        "--dest",
        type=Path,
        default=DEFAULT_DEST_DIR,
        help=f"Destination icons directory (default: {DEFAULT_DEST_DIR})",
    )
    parser.add_argument(
        "--ability-map",
        type=Path,
        default=DEFAULT_ABILITY_MAP,
        help=f"Path to ability_map.json (default: {DEFAULT_ABILITY_MAP})",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite existing icon files in icons/ (default preserves existing files).",
    )
    parser.add_argument(
        "--skip-ability-map",
        action="store_true",
        help="Only sync icons; do not update ability_map.json.",
    )
    parser.add_argument(
        "--disciplines-dir",
        type=Path,
        default=DEFAULT_DISCIPLINES_DIR,
        help=f"SwtorSim disciplines directory (default: {DEFAULT_DISCIPLINES_DIR})",
    )
    parser.add_argument(
        "--gear-json",
        type=Path,
        default=DEFAULT_GEAR_PATH,
        help=f"SwtorSim gear_abilities_talents.json (default: {DEFAULT_GEAR_PATH})",
    )
    parser.add_argument(
        "--catalog",
        type=Path,
        default=DEFAULT_CATALOG_PATH,
        help=f"Output game_catalog.json path (default: {DEFAULT_CATALOG_PATH})",
    )
    args = parser.parse_args()

    if not args.icons_src.is_dir():
        raise SystemExit(f"Source icons folder not found: {args.icons_src}")
    if not args.csv.is_file():
        raise SystemExit(f"CSV file not found: {args.csv}")

    rows, stats = sync_icons(
        icons_src=args.icons_src,
        csv_path=args.csv,
        dest_dir=args.dest,
        overwrite=args.overwrite,
    )

    print("Icon sync complete:")
    print(f"  Copied:          {stats['copied']}")
    print(f"  Aliases copied:  {stats['aliases_copied']}")
    print(f"  Preserved/skip:  {stats['skipped']}")
    print(f"  Missing source:  {stats['missing_source']}")

    if not args.skip_ability_map:
        before, after = update_ability_map(rows, args.ability_map)
        print(f"Ability map updated: {before} -> {after} entries (+{after - before})")

    if args.disciplines_dir.is_dir():
        catalog = build_game_catalog(
            rows=rows,
            disciplines_dir=args.disciplines_dir,
            gear_path=args.gear_json,
            dest_dir=args.dest,
            catalog_path=args.catalog,
        )
        print(
            f"Game catalog generated: {len(catalog['disciplines'])} disciplines, "
            f"{len(catalog['all_tacticals'])} tacticals, {len(catalog['all_implants'])} implants"
        )


if __name__ == "__main__":
    main()
