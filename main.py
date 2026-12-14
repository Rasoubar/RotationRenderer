import copy
import json
import os
import re
from typing import Literal
from PIL import Image, ImageDraw, ImageFont

# ==========================================
# CONFIGURATION
# ==========================================
ICON_SIZE = (64, 64)
OFF_GCD_SIZE = (26, 26)
GAP = 2
INNER_GAP = 2
MIN_PADDING = 16
LINE_HEIGHT = 70
PRIORITY_COL_GAP = 40
PHASE_GAP = 30
BG_COLOR = (255, 255, 255)
TEXT_COLOR = (0, 0, 0)
ICONS_DIR = "icons"
SPECS_DIR = "specs"

PHASE_HEADER_STYLE = "underline"
CORNER_RADIUS_RATIO = 0.14  # Unified corner rounding across all icons & badges


def normalize_key(key: str) -> str:
    """Strips all non-alphanumeric characters and lowercases string."""
    return re.sub(r"[^a-zA-Z0-9]", "", key).lower()


# ==========================================
# ICON RESOLVER & ROUNDED CORNER ENGINE
# ==========================================
_ICON_INDEX_CACHE: dict[str, dict[str, str]] = {}
_VALID_ICON_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def _build_icon_index(faction: str) -> dict[str, str]:
    """Builds a normalized-key -> filepath index for a faction (local overrides catalog)."""
    index: dict[str, str] = {}

    # 1. Load fallback game_catalog.json icon_index (points to icons/game/<icon>.png)
    catalog_path = "game_catalog.json"
    if os.path.isfile(catalog_path):
        try:
            with open(catalog_path, "r", encoding="utf-8") as f:
                cat = json.load(f)
            icon_idx = cat.get("icon_index", {})
            for bucket in ("shared", faction.lower()):
                for norm_k, rel_url in icon_idx.get(bucket, {}).items():
                    local_p = os.path.normpath(rel_url)
                    if os.path.isfile(local_p):
                        index[norm_k] = local_p
        except Exception:
            pass

    if not os.path.exists(ICONS_DIR):
        return index

    # 2. Local root icons/ and icons/<faction>/ override catalog entries
    search_dirs = [ICONS_DIR, os.path.join(ICONS_DIR, faction)]
    for search_dir in search_dirs:
        if os.path.isdir(search_dir):
            for fname in os.listdir(search_dir):
                full_path = os.path.join(search_dir, fname)
                if not os.path.isfile(full_path):
                    continue
                base_name, ext = os.path.splitext(fname)
                if ext.lower() in _VALID_ICON_EXTS:
                    index[normalize_key(base_name)] = full_path

    return index


def resolve_icon_path(key: str, faction: str = "imp") -> str | None:
    """Looks up an icon in O(1) from a cached index (icons/<faction>/ overrides icons/)."""
    if not key:
        return None

    faction_key = (faction or "imp").strip().lower()
    if faction_key not in _ICON_INDEX_CACHE:
        _ICON_INDEX_CACHE[faction_key] = _build_icon_index(faction_key)

    return _ICON_INDEX_CACHE[faction_key].get(normalize_key(key))


def apply_rounded_corners(
    img: Image.Image, size: tuple[int, int]
) -> Image.Image:
    """Clips any image with smooth anti-aliased rounded corners."""
    scale = 4
    w, h = size
    w_large, h_large = w * scale, h * scale

    radius_large = int(h_large * CORNER_RADIUS_RATIO)

    mask = Image.new("L", (w_large, h_large), 0)
    draw_m = ImageDraw.Draw(mask)
    draw_m.rounded_rectangle(
        [0, 0, w_large - 1, h_large - 1], radius=radius_large, fill=255
    )
    mask = mask.resize(size, Image.Resampling.LANCZOS)

    output = Image.new("RGBA", size, (0, 0, 0, 0))
    output.paste(img, (0, 0), mask)
    return output


def load_or_create_icon(
    key: str, size: tuple[int, int], faction: str = "imp"
) -> Image.Image:
    """Loads icon from disk (checking faction subfolder first) or generates priority badge."""
    file_path = resolve_icon_path(key, faction=faction)

    if file_path:
        img = Image.open(file_path).convert("RGBA")
        resized_img = img.resize(size, Image.Resampling.LANCZOS)
        return apply_rounded_corners(resized_img, size)

    # --- Fallback priority badge generation ---
    clean_key = key.strip()
    scale = 4
    w_large, h_large = size[0] * scale, size[1] * scale

    tile_large = Image.new("RGBA", (w_large, h_large), (255, 255, 255, 255))
    draw_tile = ImageDraw.Draw(tile_large)

    line_spacing = 12 * scale
    line_color = (210, 212, 220, 255)
    line_width = 1 * scale

    for offset in range(-h_large, w_large + h_large, line_spacing):
        draw_tile.line(
            [(offset, 0), (offset + h_large, h_large)],
            fill=line_color,
            width=line_width,
        )

    radius = int(h_large * CORNER_RADIUS_RATIO)
    badge_large = Image.new("RGBA", (w_large, h_large), (0, 0, 0, 0))
    mask = Image.new("L", (w_large, h_large), 0)
    draw_m = ImageDraw.Draw(mask)
    draw_m.rounded_rectangle(
        [0, 0, w_large - 1, h_large - 1], radius=radius, fill=255
    )

    badge_large.paste(tile_large, (0, 0), mask)
    draw = ImageDraw.Draw(badge_large)

    border_color = (40, 42, 48, 200)
    border_width = int(1.5 * scale)
    draw.rounded_rectangle(
        [0, 0, w_large - 1, h_large - 1],
        radius=radius,
        outline=border_color,
        width=border_width,
    )

    label_text = "PRIORITY"
    label_font_size = max(10, int(h_large * 0.12))

    try:
        label_font = ImageFont.truetype("arialbd.ttf", label_font_size)
    except OSError:
        label_font = ImageFont.load_default()

    bbox_lbl = draw.textbbox((0, 0), label_text, font=label_font)
    lbl_w = bbox_lbl[2] - bbox_lbl[0]
    lbl_x = (w_large - lbl_w) // 2
    lbl_y = int(h_large * 0.12)

    draw.text(
        (lbl_x, lbl_y), label_text, fill=(70, 75, 85, 255), font=label_font
    )

    text_len = len(clean_key)
    if text_len <= 1:
        font_scale = 0.48
    elif text_len == 2:
        font_scale = 0.40
    else:
        font_scale = 0.30

    font_size = max(18, int(h_large * font_scale))

    try:
        font = ImageFont.truetype("arialbd.ttf", font_size)
    except OSError:
        font = ImageFont.load_default()

    bbox = draw.textbbox((0, 0), clean_key, font=font)
    text_w, text_h = bbox[2] - bbox[0], bbox[3] - bbox[1]

    text_x = (w_large - text_w) // 2
    text_y = (h_large - text_h) // 2 + int(1 * scale)

    draw.text((text_x, text_y), clean_key, fill=(0, 0, 0, 255), font=font)

    return badge_large.resize(size, Image.Resampling.LANCZOS)


def get_cell_width() -> int:
    return ICON_SIZE[0]


def draw_skill_cell(
    canvas: Image.Image,
    cell_key: str,
    x: int,
    y: int,
    faction: str = "imp",
) -> int:
    parts = cell_key.split("+")
    main_key = parts[0]
    off_keys = parts[1:]
    num_off = len(off_keys)

    main_icon = load_or_create_icon(main_key, ICON_SIZE, faction=faction)
    canvas.paste(main_icon, (x, y), main_icon)

    if num_off <= 1:
        badge_dim = 26
        step = 26
        offset_xy = -8
    elif num_off == 3:
        badge_dim = 22
        offset_xy = -7
        total_span = ICON_SIZE[1] - (2 * offset_xy) - badge_dim
        step = total_span // 2
    elif num_off == 2:
        badge_dim = 22
        step = 24
        offset_xy = -7
    else:
        badge_dim = 18
        step = 22
        offset_xy = -6

    off_size = (badge_dim, badge_dim)

    for idx, off_key in enumerate(off_keys):
        if idx >= 5:
            break

        off_icon = load_or_create_icon(off_key, off_size, faction=faction)

        if idx == 0:
            off_x = x + offset_xy
            off_y = y + offset_xy
        elif idx in (1, 2):
            off_x = x + offset_xy
            off_y = y + offset_xy + int(idx * step)
        else:
            off_x = x + offset_xy + int((idx - 2) * step)
            off_y = y + offset_xy

        canvas.paste(off_icon, (off_x, off_y), off_icon)

    return ICON_SIZE[0]


# ==========================================
# LOADOUT / BUILD INFO RENDERERS
# ==========================================
def render_build_info_banner(
    build_info: dict, total_width: int
) -> Image.Image:
    """Option 1 Banner: Clean text labels using the wrap_labeled_text helper."""
    font_bold = get_font("arialbd.ttf", 15)
    font_regular = get_font("arial.ttf", 15)
    max_w = total_width - (MIN_PADDING * 2)

    tactical = build_info.get("tactical", "").strip() or "None"
    implants_list = build_info.get("implants", [])
    implants_str = ", ".join(implants_list) if implants_list else "None"

    raw_tree = build_info.get("tree_choices", [])
    sorted_tree = sorted(
        raw_tree,
        key=lambda x: x.get("level", 0) if isinstance(x, dict) else 0,
    )

    tree_units = []
    for idx, item in enumerate(sorted_tree):
        delim = " | " if idx < len(sorted_tree) - 1 else ""
        if isinstance(item, dict):
            lvl = item.get("level", "")
            prefix = f"[Lvl {lvl}] " if lvl else ""
            tree_units.append((prefix, item.get("name", ""), delim))
        else:
            tree_units.append(("", str(item), delim))

    draw_d = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    wrapped_lines = []

    # 1. Tactical & Implants (Using the new helper)
    for lbl, val in [("Tactical: ", tactical), ("Implants: ", implants_str)]:
        wrapped_lines.extend(
            wrap_labeled_text(lbl, val, font_bold, font_regular, draw_d, max_w)
        )

    # 2. Tree Choices (Custom logic to handle bolded level prefixes within the text)
    tree_label = "Tree Choices: "
    t_lbl_w = draw_d.textbbox((0, 0), tree_label, font=font_bold)[2]

    if not tree_units:
        wrapped_lines.append([(tree_label, font_bold), ("None", font_regular)])
    else:
        curr_line = [(tree_label, font_bold)]
        curr_w = t_lbl_w

        for prefix_bold, name_reg, delim in tree_units:
            p_w = (
                draw_d.textbbox((0, 0), prefix_bold, font=font_bold)[2]
                if prefix_bold
                else 0
            )
            n_w = draw_d.textbbox((0, 0), name_reg, font=font_regular)[2]
            d_w = draw_d.textbbox((0, 0), delim, font=font_regular)[2]
            unit_total_w = p_w + n_w + d_w

            if curr_w + unit_total_w > max_w and len(curr_line) > 1:
                wrapped_lines.append(curr_line)
                indent = "   "
                ind_w = draw_d.textbbox((0, 0), indent, font=font_regular)[2]
                curr_line = [(indent, font_regular)]
                curr_w = ind_w

            if prefix_bold:
                curr_line.append((prefix_bold, font_bold))
            curr_line.append((name_reg + delim, font_regular))
            curr_w += unit_total_w

        if curr_line:
            wrapped_lines.append(curr_line)

    # 3. Delegate to banner rendering helper
    return _render_banner_base(wrapped_lines, total_width, 24)


def render_build_info_card(build_info: dict) -> Image.Image:
    """Option 2 Card: Dynamic height based strictly on content."""
    try:
        font_title = ImageFont.truetype("arialbd.ttf", 18)
        font_bold = ImageFont.truetype("arialbd.ttf", 14)
        font_regular = ImageFont.truetype("arial.ttf", 14)
    except OSError:
        font_title = ImageFont.load_default()
        font_bold = ImageFont.load_default()
        font_regular = ImageFont.load_default()

    raw_tree = build_info.get("tree_choices", [])
    sorted_tree = sorted(
        raw_tree,
        key=lambda x: x.get("level", 0) if isinstance(x, dict) else 0,
    )

    card_width = 300

    # 1. Pre-calculate height dynamically
    tactical = build_info.get("tactical", "").strip() or "None"
    implants = build_info.get("implants", [])

    calc_y = 55 + 24 + 35  # Header + Tactical
    calc_y += 24 + (len(implants) * 22 if implants else 24) + 10  # Implants
    calc_y += (
        24 + (len(sorted_tree) * 22 if sorted_tree else 24) + MIN_PADDING
    )  # Tree

    card_height = calc_y

    # 2. Render Card
    card = Image.new("RGBA", (card_width, card_height), BG_COLOR)
    draw = ImageDraw.Draw(card)

    draw.text(
        (MIN_PADDING, MIN_PADDING),
        "BUILD & LOADOUT",
        fill=TEXT_COLOR,
        font=font_title,
    )
    draw.line(
        [(MIN_PADDING, 42), (card_width - MIN_PADDING, 42)],
        fill=(180, 185, 195, 255),
        width=2,
    )

    curr_y = 55

    # Tactical
    draw.text((MIN_PADDING, curr_y), "Tactical:", fill=TEXT_COLOR, font=font_bold)
    curr_y += 24
    draw.text(
        (MIN_PADDING + 12, curr_y),
        f"- {tactical}",
        fill=(50, 55, 65, 255),
        font=font_regular,
    )
    curr_y += 35

    # Implants
    draw.text((MIN_PADDING, curr_y), "Implants:", fill=TEXT_COLOR, font=font_bold)
    curr_y += 24
    if not implants:
        draw.text(
            (MIN_PADDING + 12, curr_y),
            "- None",
            fill=(50, 55, 65, 255),
            font=font_regular,
        )
        curr_y += 24
    else:
        for imp in implants:
            draw.text(
                (MIN_PADDING + 12, curr_y),
                f"- {imp}",
                fill=(50, 55, 65, 255),
                font=font_regular,
            )
            curr_y += 22
        curr_y += 10

    # Key Tree Choices
    draw.text(
        (MIN_PADDING, curr_y),
        "Key Tree Choices:",
        fill=TEXT_COLOR,
        font=font_bold,
    )
    curr_y += 24

    if not sorted_tree:
        draw.text(
            (MIN_PADDING + 12, curr_y),
            "- None",
            fill=(50, 55, 65, 255),
            font=font_regular,
        )
    else:
        for item in sorted_tree:
            curr_x = MIN_PADDING + 12
            draw.text(
                (curr_x, curr_y), "- ", fill=(50, 55, 65, 255), font=font_regular
            )
            curr_x += draw.textbbox((0, 0), "- ", font=font_regular)[2]

            if isinstance(item, dict):
                lvl = item.get("level")
                if lvl:
                    lvl_str = f"Lvl {lvl}: "
                    draw.text(
                        (curr_x, curr_y), lvl_str, fill=TEXT_COLOR, font=font_bold
                    )
                    curr_x += draw.textbbox((0, 0), lvl_str, font=font_bold)[2]

                name_str = item.get("name", "")
                draw.text(
                    (curr_x, curr_y),
                    name_str,
                    fill=(50, 55, 65, 255),
                    font=font_regular,
                )
            else:
                draw.text(
                    (curr_x, curr_y),
                    str(item),
                    fill=(50, 55, 65, 255),
                    font=font_regular,
                )

            curr_y += 22

    return card


def wrap_labeled_text(
        label_text: str,
        content_text: str,
        font_bold: ImageFont.ImageFont,
        font_regular: ImageFont.ImageFont,
        draw_context: ImageDraw.ImageDraw,
        max_width: int
) -> list[list[tuple[str, ImageFont.ImageFont]]]:
    """Wraps text with a bold prefix label and indents subsequent lines."""
    wrapped = []
    curr_w = draw_context.textbbox((0, 0), label_text, font=font_bold)[2]
    curr_line = [(label_text, font_bold)]

    # Handle empty content gracefully
    if not content_text.strip():
        wrapped.append(curr_line + [("None", font_regular)])
        return wrapped

    for word in content_text.split(" "):
        prefix = " " if len(curr_line) > 1 else ""
        word_w = draw_context.textbbox((0, 0), prefix + word, font=font_regular)[2]

        if curr_w + word_w <= max_width:
            curr_line.append((prefix + word, font_regular))
            curr_w += word_w
        else:
            wrapped.append(curr_line)
            indent = "   "
            ind_w = draw_context.textbbox((0, 0), indent + word, font=font_regular)[2]
            curr_line = [(indent + word, font_regular)]
            curr_w = ind_w

    if curr_line:
        wrapped.append(curr_line)

    return wrapped


def render_notes_banner(notes: list[str], total_width: int) -> Image.Image:
    """Bottom Notes Strip with clean text labels."""
    font_bold = get_font("arialbd.ttf", 15)
    font_regular = get_font("arial.ttf", 15)

    max_w = total_width - (MIN_PADDING * 2)
    draw_d = ImageDraw.Draw(Image.new("RGBA", (1, 1)))

    full_notes_text = " | ".join(n.strip() for n in notes if n.strip())

    # Use the helper to instantly generate the wrapped notes layout
    wrapped_lines = wrap_labeled_text(
        "NOTES: ", full_notes_text, font_bold, font_regular, draw_d, max_w
    )

    return _render_banner_base(wrapped_lines, total_width, 22)


def render_notes_card(
    notes: list[str], target_width: int | None = None
) -> Image.Image:
    """Side Notes Card: Draws a dash ONLY on the first line of each note point."""
    try:
        font_title = ImageFont.truetype("arialbd.ttf", 18)
        font_regular = ImageFont.truetype("arial.ttf", 14)
    except OSError:
        font_title = ImageFont.load_default()
        font_regular = ImageFont.load_default()

    card_width = target_width if target_width else 300
    max_text_w = card_width - (MIN_PADDING * 2) - 20

    dummy = Image.new("RGBA", (1, 1))
    draw_d = ImageDraw.Draw(dummy)

    grouped_notes_lines = []

    for note in notes:
        words = note.strip().split(" ")
        curr_line = []
        curr_w = 0
        note_lines = []

        for word in words:
            prefix = " " if curr_line else ""
            w_w = draw_d.textbbox((0, 0), prefix + word, font=font_regular)[2]

            if curr_w + w_w <= max_text_w:
                curr_line.append(prefix + word)
                curr_w += w_w
            else:
                note_lines.append("".join(curr_line))
                curr_line = [word]
                curr_w = draw_d.textbbox((0, 0), word, font=font_regular)[2]

        if curr_line:
            note_lines.append("".join(curr_line))

        if note_lines:
            grouped_notes_lines.append(note_lines)

    total_lines = sum(len(lines) for lines in grouped_notes_lines)
    card_height = 60 + (total_lines * 22) + MIN_PADDING
    if not target_width:
        card_height = max(card_height, 200)

    card = Image.new("RGBA", (card_width, card_height), BG_COLOR)
    draw = ImageDraw.Draw(card)

    draw.text(
        (MIN_PADDING, MIN_PADDING),
        "NOTES & TIPS",
        fill=TEXT_COLOR,
        font=font_title,
    )
    draw.line(
        [(MIN_PADDING, 42), (card_width - MIN_PADDING, 42)],
        fill=(180, 185, 195, 255),
        width=2,
    )

    curr_y = 55
    bullet_indent = MIN_PADDING + 14

    for note_lines in grouped_notes_lines:
        for idx, line in enumerate(note_lines):
            if idx == 0:
                draw.text(
                    (MIN_PADDING, curr_y),
                    "-",
                    fill=(70, 75, 85, 255),
                    font=font_regular,
                )
            draw.text(
                (bullet_indent, curr_y),
                line,
                fill=(50, 55, 65, 255),
                font=font_regular,
            )
            curr_y += 22

    return card

def _render_banner_base(
    wrapped_lines: list[list[tuple[str, ImageFont.ImageFont]]],
    total_width: int,
    line_spacing: int = 24,
) -> Image.Image:
    """Helper to draw standard banner backgrounds, borders, and text lines."""
    banner_h = (len(wrapped_lines) * line_spacing) + 16

    banner = Image.new("RGBA", (total_width, banner_h), (245, 247, 250, 255))
    draw = ImageDraw.Draw(banner)

    # Draw top and bottom border lines
    draw.line([(0, 0), (total_width, 0)], fill=(210, 215, 225, 255), width=2)
    draw.line(
        [(0, banner_h - 1), (total_width, banner_h - 1)],
        fill=(210, 215, 225, 255),
        width=2,
    )

    curr_y = 10 if line_spacing == 24 else 8
    for line in wrapped_lines:
        curr_x = MIN_PADDING
        for text, font_obj in line:
            draw.text(
                (curr_x, curr_y), text, fill=(30, 35, 45, 255), font=font_obj
            )
            bbox = draw.textbbox((0, 0), text, font=font_obj)
            curr_x += bbox[2] - bbox[0]
        curr_y += line_spacing

    return banner
# ==========================================
# PHASE & MASTER RENDERERS
# ==========================================
def render_phase_card(
    phase: dict,
    faction: str = "imp",
    grid_direction: Literal["horizontal", "vertical"] = "horizontal",
) -> Image.Image:
    grid_data = phase.get("grid_data", [])
    priority_sections = phase.get("priority_sections", [])
    grid_title = phase.get("grid_title", "").strip()
    phase_name = phase.get("phase_name", "").strip().upper()

    try:
        font = ImageFont.truetype("arial.ttf", 16)
        font_large = ImageFont.truetype("arialbd.ttf", 18)
        font_banner = ImageFont.truetype("arialbd.ttf", 20)
    except OSError:
        font = ImageFont.load_default()
        font_large = ImageFont.load_default()
        font_banner = ImageFont.load_default()

    dummy_canvas = Image.new("RGBA", (1, 1))
    draw_dummy = ImageDraw.Draw(dummy_canvas)

    banner_height = 40 if phase_name else 0
    grid_start_y = banner_height + MIN_PADDING
    grid_title_width = 0

    if grid_title:
        t_bbox = draw_dummy.textbbox((0, 0), grid_title, font=font_large)
        grid_title_width = t_bbox[2] - t_bbox[0]
        grid_start_y += 30

    grid_cells = []
    max_grid_width = grid_title_width
    cell_w = get_cell_width()
    effective_dir = phase.get("display_mode") or grid_direction
    if effective_dir in ("grid_v", "vertical_list"):
        effective_dir = "vertical"

    if effective_dir == "vertical":
        max_col_len = 0
        for c_idx, col in enumerate(grid_data):
            x = MIN_PADDING + c_idx * (cell_w + MIN_PADDING)
            for r_idx, cell_key in enumerate(col):
                y = grid_start_y + r_idx * (ICON_SIZE[1] + MIN_PADDING)
                grid_cells.append((cell_key, x, y))
            if len(col) > max_col_len:
                max_col_len = len(col)

        if grid_data:
            cols_w = len(grid_data) * (cell_w + MIN_PADDING)
            if cols_w > max_grid_width:
                max_grid_width = cols_w

        grid_height = (
            grid_start_y + max_col_len * (ICON_SIZE[1] + MIN_PADDING)
            if max_col_len > 0
            else grid_start_y
        )
    else:
        for r_idx, row in enumerate(grid_data):
            curr_x = MIN_PADDING
            y = grid_start_y + r_idx * (ICON_SIZE[1] + MIN_PADDING)

            for cell_key in row:
                grid_cells.append((cell_key, curr_x, y))
                curr_x += cell_w + MIN_PADDING

            row_w = curr_x - MIN_PADDING
            if row_w > max_grid_width:
                max_grid_width = row_w

        grid_rows = len(grid_data)
        grid_height = (
            grid_start_y + grid_rows * (ICON_SIZE[1] + MIN_PADDING)
            if grid_rows > 0
            else grid_start_y
        )

    priority_col_widths = []
    max_priority_height = 0

    for title, items in priority_sections:
        title_bbox = draw_dummy.textbbox((0, 0), title, font=font_large)
        title_w = title_bbox[2] - title_bbox[0]

        max_item_w = 0
        for num_label, skill_key, note in items:
            cell_w = get_cell_width()
            item_w = 25 + cell_w
            if note:
                n_bbox = draw_dummy.textbbox((0, 0), note, font=font)
                item_w += 16 + (n_bbox[2] - n_bbox[0])

            if item_w > max_item_w:
                max_item_w = item_w

        col_w = max(title_w, max_item_w)
        priority_col_widths.append(col_w)

        col_h = 35 + (len(items) * LINE_HEIGHT)
        if col_h > max_priority_height:
            max_priority_height = col_h

    total_priority_width = (
        sum(priority_col_widths)
        + (len(priority_sections) - 1) * PRIORITY_COL_GAP
        if priority_sections
        else 0
    )

    card_width = max(
        MIN_PADDING + max_grid_width + MIN_PADDING,
        MIN_PADDING + total_priority_width + MIN_PADDING,
        450,
    )
    card_height = grid_height + max_priority_height + MIN_PADDING + 10

    card = Image.new("RGBA", (card_width, card_height), BG_COLOR)
    draw = ImageDraw.Draw(card)

    if phase_name:
        b_bbox = draw.textbbox((0, 0), phase_name, font=font_banner)
        b_h = b_bbox[3] - b_bbox[1]

        text_y = MIN_PADDING
        draw.text(
            (MIN_PADDING, text_y),
            phase_name,
            fill=TEXT_COLOR,
            font=font_banner,
        )
        line_y = text_y + b_h + 8
        draw.line(
            [(MIN_PADDING, line_y), (card_width - MIN_PADDING, line_y)],
            fill=(180, 185, 195, 255),
            width=2,
        )

    if grid_title:
        draw.text(
            (MIN_PADDING, banner_height + MIN_PADDING),
            grid_title,
            fill=TEXT_COLOR,
            font=font_large,
        )

    for cell_key, x, y in grid_cells:
        draw_skill_cell(card, cell_key, x, y, faction=faction)

    curr_col_x = MIN_PADDING
    start_y = grid_height + 15

    for idx, (title, items) in enumerate(priority_sections):
        curr_y = start_y
        draw.text((curr_col_x, curr_y), title, fill=TEXT_COLOR, font=font_large)
        curr_y += 35

        for num_label, skill_key, note in items:
            draw.text(
                (curr_col_x, curr_y + 20),
                num_label,
                fill=TEXT_COLOR,
                font=font_large,
            )

            icon_x = curr_col_x + 25
            cell_w = draw_skill_cell(
                card, skill_key, icon_x, curr_y, faction=faction
            )

            if note:
                draw.text(
                    (icon_x + cell_w + 16, curr_y + 20),
                    note,
                    fill=TEXT_COLOR,
                    font=font,
                )

            curr_y += LINE_HEIGHT

        curr_col_x += priority_col_widths[idx] + PRIORITY_COL_GAP

    return card

def get_font(
    name: str = "arial.ttf", size: int = 14, bold: bool = False
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Safe font loader with default fallback to prevent repeated try/except blocks."""
    font_file = "arialbd.ttf" if bold else name
    try:
        return ImageFont.truetype(font_file, size)
    except OSError:
        return ImageFont.load_default()

def _draw_main_header(
    draw: ImageDraw.ImageDraw,
    spec_title: str,
    width: int,
    height: int,
    font: ImageFont.ImageFont,
):
    """Draws dark header bar with centered spec title."""
    draw.rectangle([0, 0, width, height], fill=(15, 18, 25, 255))
    bbox = draw.textbbox((0, 0), spec_title.upper(), font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text(
        ((width - tw) // 2, (height - th) // 2),
        spec_title.upper(),
        fill=(255, 255, 255, 255),
        font=font,
    )

def create_master_spec_image(
    spec_data: dict,
    layout_mode: Literal["stacked", "side_by_side"] = "stacked",
    notes_style: Literal["footer", "fill_shortest"] = "footer",
    grid_direction: Literal["horizontal", "vertical"] = "horizontal",
) -> Image.Image:
    phases = spec_data.get("phases", [])
    build_info = spec_data.get("build_info", {})
    notes = spec_data.get("notes", [])
    spec_title = spec_data.get("spec_name", "").strip()
    faction = spec_data.get("faction", "imp")

    if not phases:
        return Image.new("RGB", (450, 200), BG_COLOR)

    phase_cards = [
        render_phase_card(phase, faction=faction, grid_direction=grid_direction)
        for phase in phases
    ]
    font_main_header = get_font("arialbd.ttf", 24)
    header_height = 60 if spec_title else 0

    # ---------------------------------------------------------
    # STACKED LAYOUT
    # ---------------------------------------------------------
    if layout_mode == "stacked":
        total_w = max(max(c.width for c in phase_cards), 520)

        has_build = any(build_info.values())
        build_banner = (
            render_build_info_banner(build_info, total_w)
            if has_build
            else None
        )
        banner_h = build_banner.height if build_banner else 0

        notes_banner = (
            render_notes_banner(notes, total_w) if notes else None
        )
        notes_h = notes_banner.height if notes_banner else 0

        total_h = (
            header_height
            + banner_h
            + sum(c.height for c in phase_cards)
            + (len(phase_cards) - 1) * PHASE_GAP
            + notes_h
            + MIN_PADDING * 2
        )

        master = Image.new("RGBA", (total_w, total_h), BG_COLOR)
        draw = ImageDraw.Draw(master)

        if spec_title:
            _draw_main_header(
                draw, spec_title, total_w, header_height, font_main_header
            )

        curr_y = header_height
        if build_banner:
            master.paste(build_banner, (0, curr_y), build_banner)
            curr_y += banner_h

        curr_y += MIN_PADDING
        for card in phase_cards:
            master.paste(card, (0, curr_y), card)
            curr_y += card.height + PHASE_GAP

        if notes_banner:
            master.paste(notes_banner, (0, total_h - notes_h), notes_banner)

    # ---------------------------------------------------------
    # SIDE-BY-SIDE LAYOUT
    # ---------------------------------------------------------
    else:
        has_build = any(build_info.values())
        build_card = render_build_info_card(build_info) if has_build else None

        all_columns = phase_cards[:]
        if build_card:
            all_columns.insert(0, build_card)

        total_w = (
            sum(c.width for c in all_columns)
            + (len(all_columns) - 1) * PHASE_GAP
            + MIN_PADDING * 2
        )

        if notes and notes_style == "fill_shortest":
            shortest_idx = min(
                range(len(all_columns)), key=lambda i: all_columns[i].height
            )
            shortest_col = all_columns[shortest_idx]
            notes_card = render_notes_card(
                notes, target_width=shortest_col.width
            )

            max_col_h = max(
                c.height
                + (notes_card.height + PHASE_GAP if i == shortest_idx else 0)
                for i, c in enumerate(all_columns)
            )
            total_h = header_height + max_col_h + MIN_PADDING * 2

            master = Image.new("RGBA", (total_w, total_h), BG_COLOR)
            draw = ImageDraw.Draw(master)

            if spec_title:
                _draw_main_header(
                    draw, spec_title, total_w, header_height, font_main_header
                )

            curr_x, curr_y = MIN_PADDING, header_height + MIN_PADDING
            for idx, card in enumerate(all_columns):
                master.paste(card, (curr_x, curr_y), card)
                if idx == shortest_idx:
                    note_y = curr_y + card.height + PHASE_GAP
                    master.paste(notes_card, (curr_x, note_y), notes_card)
                curr_x += card.width + PHASE_GAP

        else:
            max_col_h = max(c.height for c in all_columns)
            notes_banner = (
                render_notes_banner(notes, total_w) if notes else None
            )
            notes_h = notes_banner.height if notes_banner else 0

            total_h = header_height + max_col_h + notes_h + MIN_PADDING * 2

            master = Image.new("RGBA", (total_w, total_h), BG_COLOR)
            draw = ImageDraw.Draw(master)

            if spec_title:
                _draw_main_header(
                    draw, spec_title, total_w, header_height, font_main_header
                )

            curr_x, curr_y = MIN_PADDING, header_height + MIN_PADDING
            for card in all_columns:
                master.paste(card, (curr_x, curr_y), card)
                curr_x += card.width + PHASE_GAP

            if notes_banner:
                master.paste(notes_banner, (0, total_h - notes_h), notes_banner)

    return master.convert("RGB")

# ==========================================
# JSON PERSISTENCE
# ==========================================
def save_spec_profile(spec_data: dict):
    os.makedirs(SPECS_DIR, exist_ok=True)
    clean_name = spec_data.get("spec_name", "spec_profile").strip().lower()
    clean_name = clean_name.replace(" ", "_")
    filename = os.path.join(SPECS_DIR, f"{clean_name}.json")

    with open(filename, "w", encoding="utf-8") as f:
        json.dump(spec_data, f, indent=4)
    print(f"\n💾 Saved profile to '{filename}'!")


def load_spec_profile() -> dict | None:
    os.makedirs(SPECS_DIR, exist_ok=True)
    files = [f for f in os.listdir(SPECS_DIR) if f.endswith(".json")]

    if not files:
        print("⚠️ No saved spec JSON profiles found in 'specs/' folder.")
        return None

    print("\n--- LOAD SPEC PROFILE ---")
    for idx, f in enumerate(files, 1):
        print(f"  {idx}. {f}")

    choice = input("\nSelect profile to load (or Enter to cancel): ").strip()
    if choice.isdigit() and 1 <= int(choice) <= len(files):
        target_path = os.path.join(SPECS_DIR, files[int(choice) - 1])
        with open(target_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            print(f"✅ Loaded profile from '{target_path}'.")
            return data
    return None


# ==========================================
# INTERACTIVE SETUP & CLI EDITORS
# ==========================================

def prompt_tree_choices() -> list[dict]:
    """Helper to prompt for and collect level-based skill tree choices, returning a sorted list."""
    tree_choices = []
    print("\nEnter Skill Tree Choices (Press ENTER on Level to finish):")
    tree_idx = 1
    while True:
        lvl_input = input(f"  [{tree_idx}] Level Number (e.g., 73): ").strip()
        if not lvl_input:
            break

        try:
            lvl_num = int(lvl_input)
        except ValueError:
            lvl_num = lvl_input

        name = input(f"  [{tree_idx}] Choice Name (e.g., Severing Slash): ").strip()
        if name:
            tree_choices.append({"level": lvl_num, "name": name})
        tree_idx += 1

    tree_choices.sort(key=lambda x: x["level"] if isinstance(x["level"], int) else 0)
    return tree_choices

def prompt_build_info_creation() -> dict:
    """Prompt user to add Tacticals, Implants, and Level-based Skill Tree choices."""
    print("\n==========================================")
    print("      CONFIGURE BUILD & LOADOUT INFO")
    print("==========================================")

    tactical = input(
        "Tactical (e.g., 'Two-Time Explosive' or Enter to skip): "
    ).strip()

    print("\nEnter Implants (Press ENTER when done):")
    implants = prompt_item_list("Implant")

    tree_choices = prompt_tree_choices()

    return {
        "tactical": tactical,
        "implants": implants,
        "tree_choices": tree_choices,
    }

def prompt_item_list(label: str = "Item") -> list[str]:
    """Generic helper to collect text inputs until an empty string is entered."""
    items = []
    idx = 1
    while True:
        val = input(f"  {label} {idx} (Enter to stop): ").strip()
        if not val:
            break
        items.append(val)
        idx += 1
    return items

def edit_build_info_menu(spec_data: dict):
    build_info = spec_data.setdefault(
        "build_info", {"tactical": "", "implants": [], "tree_choices": []}
    )

    while True:
        tactical = build_info.get("tactical", "None") or "None"
        implants = ", ".join(build_info.get("implants", [])) or "None"

        raw_tree = build_info.get("tree_choices", [])
        sorted_tree = sorted(
            raw_tree,
            key=lambda x: x.get("level", 0) if isinstance(x, dict) else 0,
        )

        tree_str_list = []
        for item in sorted_tree:
            if isinstance(item, dict):
                tree_str_list.append(
                    f"Lvl {item.get('level')}: {item.get('name')}"
                )
            else:
                tree_str_list.append(str(item))
        tree_choices_disp = ", ".join(tree_str_list) or "None"

        print("\n--- EDIT BUILD & LOADOUT ---")
        print(f"  1. Tactical: {tactical}")
        print(f"  2. Implants: {implants}")
        print(f"  3. Tree Choices: {tree_choices_disp}")

        print(
            "\nOptions: [1] Edit Tactical | [2] Edit Implants | [3] Edit Tree Choices | [R]eset All | [B]ack"
        )
        choice = input("Choice: ").strip().lower()

        if choice == "b":
            break
        elif choice == "1":
            new_tac = input(f"New Tactical [{tactical}]: ").strip()
            if new_tac or new_tac == "":
                build_info["tactical"] = new_tac
                print("✅ Tactical updated.")
        elif choice == "2":
            new_implants = []
            print(
                "Re-entering Implants list (Press ENTER on empty to finish):"
            )
            i_num = 1
            while True:
                imp = input(f"  Implant {i_num}: ").strip()
                if not imp:
                    break
                new_implants.append(imp)
                i_num += 1
            build_info["implants"] = new_implants
            print("✅ Implants updated.")
        elif choice == "3":
            print("Re-entering Tree Choices (Press ENTER on Level to finish):")
            build_info["tree_choices"] = prompt_tree_choices()
            print("✅ Tree Choices updated.")
        elif choice == "r":
            spec_data["build_info"] = {
                "tactical": "",
                "implants": [],
                "tree_choices": [],
            }
            print("✅ Build Info reset.")


def edit_notes_menu(spec_data: dict):
    notes = spec_data.setdefault("notes", [])

    while True:
        print("\n--- EDIT NOTES & TIPS ---")
        if not notes:
            print("  (No notes currently configured)")
        else:
            for idx, n in enumerate(notes, 1):
                print(f"  {idx}. {n}")

        print(
            "\nOptions: [A]dd Note | [E]dit Note | [D]elete Note | [C]lear All | [B]ack"
        )
        choice = input("Choice: ").strip().lower()

        if choice == "b":
            break
        elif choice == "a":
            new_note = input("Enter new note: ").strip()
            if new_note:
                notes.append(new_note)
                print("✅ Note added.")
        elif choice == "e" and notes:
            idx_str = input(
                f"Select note number to edit (1-{len(notes)}): "
            ).strip()
            if idx_str.isdigit() and 1 <= int(idx_str) <= len(notes):
                n_idx = int(idx_str) - 1
                updated = input(f"Edit [{notes[n_idx]}]: ").strip()
                if updated:
                    notes[n_idx] = updated
                    print("✅ Note updated.")
        elif choice == "d" and notes:
            idx_str = input(
                f"Select note number to delete (1-{len(notes)}): "
            ).strip()
            if idx_str.isdigit() and 1 <= int(idx_str) <= len(notes):
                removed = notes.pop(int(idx_str) - 1)
                print(f"✅ Deleted note: '{removed}'")
        elif choice == "c":
            spec_data["notes"] = []
            notes = spec_data["notes"]
            print("✅ Notes cleared.")


def edit_grid_menu(grid_data: list, grid_title: str) -> str:
    while True:
        print("\n--- EDIT ROTATION GRID ---")
        print(f'Title: "{grid_title}"' if grid_title else "Title: (None)")
        if not grid_data:
            print("Grid is currently empty.")
        else:
            for idx, row in enumerate(grid_data, 1):
                print(f"  Row {idx}: {', '.join(row)}")

        print(
            "\nOptions: [T]itle | [E]dit Row | [A]dd Row | [D]elete Row | [B]ack"
        )
        choice = input("Choice: ").strip().lower()

        if choice == "b":
            break
        elif choice == "t":
            new_title = input(f"Enter Grid Title [{grid_title}]: ").strip()
            if new_title or new_title == "":
                grid_title = new_title
                print("✅ Grid Title updated.")
        elif choice == "a":
            print(
                "\nEntering abilities for new row (press Enter on empty to finish row):"
            )
            new_row = []
            a_idx = 1
            while True:
                skill = input(f"  Ability {a_idx}: ").strip()
                if not skill:
                    break
                new_row.append(skill)
                a_idx += 1
            if new_row:
                grid_data.append(new_row)
                print("✅ Row added.")
        elif choice == "e" and grid_data:
            r_idx_str = input(
                f"Row number to edit (1-{len(grid_data)}): "
            ).strip()
            if r_idx_str.isdigit() and 1 <= int(r_idx_str) <= len(grid_data):
                r_idx = int(r_idx_str) - 1
                print(
                    f"Re-entering abilities for Row {r_idx + 1} (press Enter on empty to finish):"
                )
                updated_row = []
                a_idx = 1
                while True:
                    skill = input(f"  Ability {a_idx}: ").strip()
                    if not skill:
                        break
                    updated_row.append(skill)
                    a_idx += 1
                if updated_row:
                    grid_data[r_idx] = updated_row
                    print("✅ Row updated.")
        elif choice == "d" and grid_data:
            r_idx_str = input(
                f"Row number to delete (1-{len(grid_data)}): "
            ).strip()
            if r_idx_str.isdigit() and 1 <= int(r_idx_str) <= len(grid_data):
                removed = grid_data.pop(int(r_idx_str) - 1)
                print(f"✅ Deleted Row: {', '.join(removed)}")

    return grid_title


def edit_priority_menu(priority_sections: list):
    while True:
        print("\n--- EDIT PRIORITY LISTS ---")
        if not priority_sections:
            print("No priority lists configured.")
        else:
            for p_idx, (title, items) in enumerate(priority_sections, 1):
                print(f"  {p_idx}. {title} ({len(items)} items)")

        print(
            "\nOptions: [E]dit List | [A]dd New List | [D]elete List | [B]ack"
        )
        choice = input("Choice: ").strip().lower()

        if choice == "b":
            break
        elif choice == "a":
            title = input("Enter new list title (e.g. 'M Priority:'): ").strip()
            if not title:
                title = "Priority:"
            priority_sections.append((title, []))
            print(f"✅ List '{title}' added.")
        elif choice == "e" and priority_sections:
            l_idx_str = input(
                f"List number to edit (1-{len(priority_sections)}): "
            ).strip()
            if l_idx_str.isdigit() and 1 <= int(l_idx_str) <= len(
                priority_sections
            ):
                l_idx = int(l_idx_str) - 1
                edit_single_priority_list(priority_sections, l_idx)
        elif choice == "d" and priority_sections:
            l_idx_str = input(
                f"List number to delete (1-{len(priority_sections)}): "
            ).strip()
            if l_idx_str.isdigit() and 1 <= int(l_idx_str) <= len(
                priority_sections
            ):
                removed_title, _ = priority_sections.pop(int(l_idx_str) - 1)
                print(f"✅ Deleted list '{removed_title}'.")


def edit_single_priority_list(priority_sections: list, l_idx: int):
    while True:
        title, items = priority_sections[l_idx]
        print(f'\n--- EDITING LIST: "{title}" ---')
        print(f'1. Title: "{title}"')
        print("2. Items:")
        for idx, (lbl, skill, note) in enumerate(items, 1):
            note_str = f" {note}" if note else ""
            print(f"    [{idx}] Label: '{lbl}' | Skill: '{skill}'{note_str}")

        print(
            "\nOptions: [T]itle | [A]dd Item | [E]dit Item | [D]elete Item | [B]ack"
        )
        choice = input("Choice: ").strip().lower()

        if choice == "b":
            break
        elif choice == "t":
            new_title = input(f"New Title [{title}]: ").strip()
            if new_title:
                priority_sections[l_idx] = (new_title, items)
                print("✅ Title updated.")
        elif choice == "a":
            skill_key = input("  New Item Skill Key: ").strip()
            if skill_key:
                default_lbl = str(len(items) + 1)
                lbl = input(f"  Label number/symbol [{default_lbl}]: ").strip()
                if not lbl:
                    lbl = default_lbl
                note = input("  Optional note: ").strip()
                if note and not note.startswith("("):
                    note = f"({note})"
                items.append((lbl, skill_key, note))
                print("✅ Item added.")
        elif choice == "e" and items:
            i_idx_str = input(
                f"  Item number to edit (1-{len(items)}): "
            ).strip()
            if i_idx_str.isdigit() and 1 <= int(i_idx_str) <= len(items):
                i_idx = int(i_idx_str) - 1
                curr_lbl, curr_skill, curr_note = items[i_idx]

                new_skill = input(f"  Skill Key [{curr_skill}]: ").strip()
                if not new_skill:
                    new_skill = curr_skill

                new_lbl = input(f"  Label [{curr_lbl}]: ").strip()
                if not new_lbl:
                    new_lbl = curr_lbl

                new_note = input(f"  Note [{curr_note}]: ").strip()
                if not new_note and new_note != "":
                    new_note = curr_note
                elif new_note and not new_note.startswith("("):
                    new_note = f"({new_note})"

                items[i_idx] = (new_lbl, new_skill, new_note)
                print("✅ Item updated.")
        elif choice == "d" and items:
            i_idx_str = input(
                f"  Item number to delete (1-{len(items)}): "
            ).strip()
            if i_idx_str.isdigit() and 1 <= int(i_idx_str) <= len(items):
                removed = items.pop(int(i_idx_str) - 1)
                print(f"✅ Deleted item: {removed[1]}")


def edit_single_phase_content(phase: dict):
    while True:
        p_name = phase.get("phase_name", "Phase")
        g_title = phase.get("grid_title", "")
        grid_data = phase.setdefault("grid_data", [])
        priority_sections = phase.setdefault("priority_sections", [])

        print("\n==========================================")
        print(f'        EDITING PHASE: "{p_name}"')
        print("==========================================")
        print(f'1. Phase Name: "{p_name}"')
        print(
            f'2. Grid Title: "{g_title}"'
            if g_title
            else "2. Grid Title: (None)"
        )
        print(f"3. Rotation Grid: ({len(grid_data)} rows)")
        print(f"4. Priority Lists: ({len(priority_sections)} lists)")

        print(
            "\nOptions: [1] Phase Name | [2] Grid Title | [3] Edit Grid Rows | [4] Edit Priority Lists | [B]ack"
        )
        choice = input("Choice: ").strip().lower()

        if choice == "b":
            break
        elif choice == "1":
            new_name = input(f"New Phase Name [{p_name}]: ").strip()
            if new_name:
                phase["phase_name"] = new_name
                print("✅ Phase Name updated.")
        elif choice == "2":
            new_g_title = input(f"New Grid Title [{g_title}]: ").strip()
            if new_g_title or new_g_title == "":
                phase["grid_title"] = new_g_title
                print("✅ Grid Title updated.")
        elif choice == "3":
            phase["grid_title"] = edit_grid_menu(
                grid_data, phase.get("grid_title", "")
            )
        elif choice == "4":
            edit_priority_menu(priority_sections)


def edit_phases_menu(spec_data: dict):
    phases = spec_data.setdefault("phases", [])
    while True:
        print("\n--- EDIT PHASES ---")
        if not phases:
            print("No phases configured.")
        else:
            for idx, p in enumerate(phases, 1):
                grid_len = len(p.get("grid_data", []))
                prio_len = len(p.get("priority_sections", []))
                print(
                    f"  {idx}. {p.get('phase_name', 'Phase')} [{grid_len} Grid Rows | {prio_len} Priority Lists]"
                )

        print(
            "\nOptions: [E]dit Phase Contents | [A]dd New Phase | [D]elete Phase | [B]ack"
        )
        choice = input("Choice: ").strip().lower()

        if choice == "b":
            break
        elif choice == "a":
            new_phase = prompt_phase_creation(len(phases) + 1)
            phases.append(new_phase)
            print("✅ Phase added.")
        elif choice == "e" and phases:
            idx_str = input(
                f"Select Phase to edit (1-{len(phases)}): "
            ).strip()
            if idx_str.isdigit() and 1 <= int(idx_str) <= len(phases):
                p_idx = int(idx_str) - 1
                edit_single_phase_content(phases[p_idx])
        elif choice == "d" and phases:
            idx_str = input(
                f"Select Phase to delete (1-{len(phases)}): "
            ).strip()
            if idx_str.isdigit() and 1 <= int(idx_str) <= len(phases):
                removed = phases.pop(int(idx_str) - 1)
                print(f"✅ Deleted Phase: {removed.get('phase_name')}")


def prompt_phase_creation(phase_number: int) -> dict:
    print("\n==========================================")
    print(f"         CONFIGURE PHASE {phase_number}")
    print("==========================================")

    phase_name = input(
        f"Phase Name (e.g. 'Normal Rotation (>30%)' or 'Execute Phase (<30%)'): "
    ).strip()
    if not phase_name:
        phase_name = f"Phase {phase_number}"

    grid_title = input(
        "Rotation Grid Title (e.g. 'Opener & Main Grid:' or Enter to skip): "
    ).strip()

    print(
        "\nEnter abilities one by one (use '+' for off-GCDs, e.g., DeathField+Recklessness)."
    )
    print("  • Press ENTER on an empty line to finish current row.")
    print("  • Press ENTER on an empty row to finish grid setup.")

    grid_data = []
    row_num = 1
    while True:
        print(f"\n--- Row {row_num} ---")
        current_row = []
        ability_num = 1
        while True:
            skill = input(
                f"  Ability {ability_num} (or Enter to finish row): "
            ).strip()
            if not skill:
                break
            current_row.append(skill)
            ability_num += 1

        if not current_row:
            break
        grid_data.append(current_row)
        row_num += 1

    priority_sections = []
    print("\n--- PRIORITY LISTS FOR THIS PHASE ---")
    while True:
        add_prio = (
            input("Add a priority list to this phase? (y/n) [y]: ")
            .strip()
            .lower()
        )
        if add_prio and add_prio != "y":
            break

        title = input("List title (e.g. 'M Priority:'): ").strip() or "Priority:"
        items = []
        item_num = 1

        print(
            f"Entering items for '{title}' (Press ENTER on empty Skill Key when done):"
        )
        while True:
            skill_key = input(f"  [{item_num}] Skill Key: ").strip()
            if not skill_key:
                break

            num_label = (
                input(f"  [{item_num}] Label [{item_num}]: ").strip()
                or str(item_num)
            )
            note = input(f"  [{item_num}] Optional note: ").strip()
            if note and not note.startswith("("):
                note = f"({note})"

            items.append((num_label, skill_key, note))
            item_num += 1

        if items:
            priority_sections.append((title, items))

    return {
        "phase_name": phase_name,
        "grid_title": grid_title,
        "grid_data": grid_data,
        "priority_sections": priority_sections,
    }


def display_spec_preview(spec_data: dict, output_file: str, layout_mode: str):
    print("\n" + "=" * 65)
    print("               MULTI-PHASE ROTATION CHART PREVIEW")
    print("=" * 65)
    print(f"[SPEC NAME]: {spec_data.get('spec_name', 'Unnamed Spec')}")
    print(
        f"[FACTION]: {spec_data.get('faction', 'imp').upper()} (imp / pub)"
    )
    print(f"[LAYOUT MODE]: {layout_mode.upper()} (Stacked / Side-by-Side)")

    build_info = spec_data.get("build_info", {})
    tactical = build_info.get("tactical", "None") or "None"
    implants = ", ".join(build_info.get("implants", [])) or "None"

    raw_tree = build_info.get("tree_choices", [])
    tree_str_list = []
    for item in raw_tree:
        if isinstance(item, dict):
            lvl = item.get("level")
            lvl_prefix = f"Lvl {lvl}: " if lvl else ""
            tree_str_list.append(f"{lvl_prefix}{item.get('name', '')}")
        else:
            tree_str_list.append(str(item))

    tree_choices = ", ".join(tree_str_list) or "None"

    print(
        f"[BUILD INFO]: Tactical: '{tactical}' | Implants: '{implants}' | Tree: '{tree_choices}'"
    )
    print(f"[OUTPUT FILE]: {output_file}")

    phases = spec_data.get("phases", [])
    if not phases:
        print("\n  (No phases configured)")
    else:
        for p_idx, phase in enumerate(phases, 1):
            p_name = phase.get("phase_name", "Phase")
            g_title = phase.get("grid_title", "")
            g_str = f' (Grid Title: "{g_title}")' if g_title else ""
            print(f'\n--- Phase {p_idx}: "{p_name}"{g_str} ---')

            grid_data = phase.get("grid_data", [])
            if not grid_data:
                print("  Grid: (Empty)")
            else:
                for r_idx, row in enumerate(grid_data, 1):
                    row_str = " -> ".join(f"[{item}]" for item in row)
                    print(f"    Row {r_idx}: {row_str}")

            priority_sections = phase.get("priority_sections", [])
            if not priority_sections:
                print("  Priority Lists: (None)")
            else:
                for title, items in priority_sections:
                    print(f'    List: "{title}" ({len(items)} items)')

    print("=" * 65)


# ==========================================
# MIRROR GENERATOR ENGINE
# ==========================================
def generate_mirror_spec(spec_data: dict, mapping_data: dict) -> dict:
    """Translates ability keys, icons, tree choices, build info, and text notes.
    Supports bi-directional conversion (IMP -> PUB and PUB -> IMP).
    """
    mirror_spec = copy.deepcopy(spec_data)
    raw_ability_map = mapping_data.get("ability_map", {})

    # 1. Determine current faction and toggle to the target faction
    curr_faction = mirror_spec.get("faction", "imp").lower()
    target_faction = "pub" if curr_faction == "imp" else "imp"
    mirror_spec["faction"] = target_faction

    if not raw_ability_map:
        return mirror_spec

    # 2. Build the active mapping direction:
    # If IMP -> PUB: key -> value
    # If PUB -> IMP: value -> key
    if curr_faction == "imp":
        active_map = {k: v for k, v in raw_ability_map.items()}
    else:
        active_map = {v: k for k, v in raw_ability_map.items()}

    normalized_map = {
        normalize_key(k): v.title() for k, v in active_map.items()
    }

    # Build a single longest-first word-boundary regex to prevent partial-word
    # corruption and chained double-translations across the full ability map.
    replacement_lookup: dict[str, str] = {}
    for old_term, new_term in active_map.items():
        if normalize_key(old_term) == normalize_key(new_term):
            continue

        clean_new_words = [
            w.title() for w in new_term.replace("_", " ").split()
        ]
        old_words = old_term.replace("_", " ").strip().split()
        if not old_words:
            continue

        variations = [
            (" ".join(old_words), " ".join(clean_new_words)),  # Spaced
            ("".join(old_words), "".join(clean_new_words)),  # CamelCase
            ("_".join(old_words), "_".join(clean_new_words)),  # Snake_case
            ("-".join(old_words), "-".join(clean_new_words)),  # Hyphenated
        ]
        for old_var, new_var in variations:
            if old_var:
                replacement_lookup.setdefault(old_var.lower(), new_var)

    if replacement_lookup:
        sorted_patterns = sorted(
            replacement_lookup.keys(), key=len, reverse=True
        )
        combined_regex = re.compile(
            r"(?<![a-zA-Z0-9])("
            + "|".join(re.escape(p) for p in sorted_patterns)
            + r")(?![a-zA-Z0-9])",
            re.IGNORECASE,
        )
    else:
        combined_regex = None

    def translate_text(text: str) -> str:
        if not text or combined_regex is None:
            return text
        return combined_regex.sub(
            lambda m: replacement_lookup[m.group(0).lower()], text
        )

    # 3. Translate Build & Loadout Info (Tactical, Implants, Tree Choices)
    build_info = mirror_spec.get("build_info", {})
    if build_info:
        if "tactical" in build_info:
            build_info["tactical"] = translate_text(build_info["tactical"])

        if "implants" in build_info:
            build_info["implants"] = [
                translate_text(imp) for imp in build_info.get("implants", [])
            ]

        if "tree_choices" in build_info:
            new_tree = []
            for item in build_info.get("tree_choices", []):
                if isinstance(item, dict):
                    if "name" in item:
                        item["name"] = translate_text(item["name"])
                    new_tree.append(item)
                else:
                    new_tree.append(translate_text(str(item)))
            build_info["tree_choices"] = new_tree

    # 4. Translate Rotation Grids & Priority Lists
    for phase in mirror_spec.get("phases", []):
        new_grid = []
        for row in phase.get("grid_data", []):
            new_row = []
            for cell_key in row:
                parts = cell_key.split("+")
                translated_parts = []
                for p in parts:
                    clean_p = p.strip()
                    norm_p = normalize_key(clean_p)
                    match = normalized_map.get(norm_p, clean_p)
                    translated_parts.append(match)
                new_row.append("+".join(translated_parts))
            new_grid.append(new_row)
        phase["grid_data"] = new_grid

        new_prio_sections = []
        for title, items in phase.get("priority_sections", []):
            new_items = []
            for lbl, skill_key, note in items:
                parts = skill_key.split("+")
                translated_parts = []
                for p in parts:
                    clean_p = p.strip()
                    norm_p = normalize_key(clean_p)
                    match = normalized_map.get(norm_p, clean_p)
                    translated_parts.append(match)
                new_skill_key = "+".join(translated_parts)
                new_note = translate_text(note) if note else note
                new_items.append((lbl, new_skill_key, new_note))
            new_prio_sections.append((title, new_items))
        phase["priority_sections"] = new_prio_sections

    # 5. Translate General Notes & Tips
    mirror_spec["notes"] = [
        translate_text(note) for note in mirror_spec.get("notes", [])
    ]

    return mirror_spec

def prompt_user_input():
    os.makedirs(ICONS_DIR, exist_ok=True)
    os.makedirs(SPECS_DIR, exist_ok=True)

    print("=" * 65)
    print("             SWTOR ROTATION & PRIORITY BUILDER")
    print("=" * 65)

    # Initialize with clean defaults
    spec_data = {
        "spec_name": "Unnamed Spec",
        "faction": "imp",
        "build_info": {"tactical": "", "implants": [], "tree_choices": []},
        "notes": [],
        "phases": [],
    }
    layout_mode = "stacked"  # 'stacked' or 'side_by_side'
    notes_style = "footer"  # 'footer' or 'fill_shortest'
    output_file = "rotation_output.png"

    print("\n1. Create new spec configuration")
    print("2. Load saved JSON spec profile")
    init_choice = input("Choice [1]: ").strip()

    if init_choice == "2":
        loaded = load_spec_profile()
        if loaded:
            spec_data = loaded
            spec_data.setdefault("faction", "imp")
            spec_data.setdefault(
                "build_info",
                {"tactical": "", "implants": [], "tree_choices": []},
            )
            spec_data.setdefault("notes", [])
    else:
        # Prompt for spec name, fallback to 'Unnamed Spec' if empty
        spec_name = input("\nEnter Spec Name: ").strip()
        spec_data["spec_name"] = spec_name if spec_name else "Unnamed Spec"

        # Faction Prompt
        print("\nSelect Faction:")
        print("  1. Imperial (imp)")
        print("  2. Republic (pub)")
        faction_choice = input("Choice [1]: ").strip()
        spec_data["faction"] = "pub" if faction_choice == "2" else "imp"

        # 1. Build Info Prompt
        add_build = (
            input("\nConfigure Build / Loadout Info now? (y/n) [y]: ")
            .strip()
            .lower()
        )
        if not add_build or add_build == "y":
            spec_data["build_info"] = prompt_build_info_creation()

        # 2. Notes Prompt
        add_notes = (
            input("\nConfigure Notes & Tips now? (y/n) [y]: ").strip().lower()
        )
        if not add_notes or add_notes == "y":
            notes_list = []
            print("\nEnter Notes/Tips (Press ENTER when done):")
            n_idx = 1
            while True:
                note_str = input(f"  Note {n_idx}: ").strip()
                if not note_str:
                    break
                notes_list.append(note_str)
                n_idx += 1
            spec_data["notes"] = notes_list

        # 3. Phase Creation Loop
        phase_count = 1
        while True:
            phase = prompt_phase_creation(phase_count)
            spec_data["phases"].append(phase)

            add_another = (
                input(
                    "\nAdd another phase (e.g. Execute / Sub-30% / AoE)? (y/n) [n]: "
                )
                .strip()
                .lower()
            )
            if add_another != "y":
                break
            phase_count += 1

    # ==========================================
    # INTERACTIVE CLI REVIEW & EDITING LOOP
    # ==========================================
    while True:
        display_spec_preview(spec_data, output_file, layout_mode)
        print(
            f"[NOTES STYLE]: {notes_style.upper()} (Footer Banner vs Column Fill)"
        )

        print("\nMAIN MENU:")
        print("  1. 👁️  Preview Image Window (Opens OS Viewer)")
        print("  2. 🚀 Generate & Save Final Image")
        print("  3. 📐 Toggle Layout Mode (Stacked vs Side-by-Side)")
        print(
            "  4. 📌 Toggle Notes Style (Footer Banner vs Shortest Column Fill)"
        )
        print("  5. 🎒 Edit Build / Loadout Info (Tactical, Implants, Tree)")
        print("  6. 📝 Edit Notes & Tips")
        print("  7. ✏️  Edit Phases / Spec Name")
        print("  8. 🔄 Convert Ability Names & Icons to Faction Mirror")
        print("  9. 💾 Save Spec Profile (JSON)")
        print(" 10. 📂 Load Spec Profile (JSON)")
        print(" 11. 📁 Change Output Filename")
        print(" 12. ❌ Exit")

        choice = input("\nSelect an option (1-12): ").strip()

        if choice == "1":
            master_img = create_master_spec_image(
                spec_data, layout_mode=layout_mode, notes_style=notes_style
            )
            master_img.show()
        elif choice == "2":
            master_img = create_master_spec_image(
                spec_data, layout_mode=layout_mode, notes_style=notes_style
            )
            master_img.save(output_file)
            print(f"\n✅ Generated & saved chart to '{output_file}'!")
            break
        elif choice == "3":
            layout_mode = (
                "side_by_side" if layout_mode == "stacked" else "stacked"
            )
            print(f"✅ Layout mode switched to '{layout_mode}'.")
        elif choice == "4":
            notes_style = (
                "fill_shortest" if notes_style == "footer" else "footer"
            )
            print(f"✅ Notes rendering style switched to '{notes_style}'.")
        elif choice == "5":
            edit_build_info_menu(spec_data)
        elif choice == "6":
            edit_notes_menu(spec_data)
        elif choice == "7":
            s_name = input(
                f"Spec Name [{spec_data.get('spec_name')}]: "
            ).strip()
            if s_name:
                spec_data["spec_name"] = s_name
            edit_phases_menu(spec_data)
        elif choice == "8":
            map_path = "ability_map.json"
            if not os.path.exists(map_path):
                print(
                    f"\n⚠️ Mappings file '{map_path}' not found in project directory."
                )
            else:
                current_title = spec_data.get("spec_name", "")
                print(f"\nCurrent Spec Title: '{current_title}'")
                new_title = input(
                    "Enter new Spec Title for mirror conversion (or press ENTER to keep current): "
                ).strip()

                with open(map_path, "r", encoding="utf-8") as f:
                    map_data = json.load(f)

                spec_data = generate_mirror_spec(spec_data, map_data)

                if new_title:
                    spec_data["spec_name"] = new_title

                faction_str = spec_data.get("faction", "imp").upper()
                print(
                    f"\n✅ Converted to {faction_str} mirror! Ability keys, grid icons, loadout choices, and notes updated."
                )
        elif choice == "9":
            save_spec_profile(spec_data)
        elif choice == "10":
            loaded = load_spec_profile()
            if loaded:
                spec_data = loaded
                spec_data.setdefault("faction", "imp")
                spec_data.setdefault(
                    "build_info",
                    {"tactical": "", "implants": [], "tree_choices": []},
                )
                spec_data.setdefault("notes", [])
        elif choice == "11":
            new_file = input(f"Output Filename [{output_file}]: ").strip()
            if new_file:
                if not new_file.lower().endswith(".png"):
                    new_file += ".png"
                output_file = new_file
        elif choice == "12":
            print("\nExiting. Goodbye!")
            break

if __name__ == "__main__":
    prompt_user_input()