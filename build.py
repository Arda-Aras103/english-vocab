#!/usr/bin/env python3
"""
Normalize, deduplicate, and sort English vocabulary entries into
~/antigravity/notes/40-english/vocabulary.md, and generate a fast,
offline single-file Tokyo Night viewer at ~/antigravity/apps/vocab.html.

Usage:
  python3 ~/antigravity/scripts/build_vocab.py                 # Rebuild vocab.html from vocabulary.md
  python3 ~/antigravity/scripts/build_vocab.py --normalize     # Deduplicate & sort vocabulary.md + rebuild HTML
  python3 ~/antigravity/scripts/build_vocab.py --import-inbox  # Merge 00-inbox.md into vocabulary.md + rebuild HTML
"""

import argparse
import json
import re
from collections import OrderedDict
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
_CANDIDATE_WS = _SCRIPT_DIR.parents[1] if len(_SCRIPT_DIR.parents) >= 2 else _SCRIPT_DIR
if (_CANDIDATE_WS / "notes" / "40-english" / "vocabulary.md").exists():
    WORKSPACE = _CANDIDATE_WS
    VOCAB_MD = WORKSPACE / "notes" / "40-english" / "vocabulary.md"
    TRACKER_MD = WORKSPACE / "notes" / "40-english" / "english-tracker.md"
    INBOX_MD = WORKSPACE / "notes" / "00-inbox.md"
    VOCAB_HTML = WORKSPACE / "apps" / "vocab.html"
else:
    WORKSPACE = _SCRIPT_DIR
    VOCAB_MD = _SCRIPT_DIR / "vocabulary.md"
    TRACKER_MD = _SCRIPT_DIR / "english-tracker.md"
    INBOX_MD = _SCRIPT_DIR / "inbox.md"
    VOCAB_HTML = _SCRIPT_DIR / "_site" / "index.html"

_CHUNK_ROW_RE = re.compile(
    r"^\|\s*(\d{4}-\d{2}-\d{2})\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|$"
)


def parse_chunks_from_tracker(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        m = _CHUNK_ROW_RE.match(line.strip())
        if not m:
            continue
        chunk = m.group(2).strip().strip("`")
        status = m.group(5).strip()
        mastered = ("oturdu" in status.lower()) or ("3/3" in status)
        out.append({
            "d": m.group(1).strip(),
            "c": chunk,
            "m": strip_md_inline(m.group(3).strip()),
            "ex": strip_md_inline(m.group(4).strip()),
            "s": status,
            "ok": mastered,
        })
    return out


def clean_line(s: str) -> str:
    return s.replace("\u00a0", " ").replace("\u200b", "").strip()


def format_kv_bullet(item: str, italicize_example: bool = False) -> str:
    """Ensure '- **Key:** value' formatting cleanly."""
    item = item.strip()
    # Already bolded key?
    if item.startswith("**"):
        return f"- {item}"
    m = re.match(r"^([^:]{1,60}):\s*(.+)$", item)
    if m:
        key, val = m.group(1).strip(), m.group(2).strip()
        if italicize_example and "(*" not in val:
            # Italicize inline parenthetical example like (foo bar — baz)
            val = re.sub(
                r"\(([A-Za-z][^()—–-]{1,60}?)\s+[—–-]\s+([^()]+)\)",
                r"(*\1* — \2)",
                val,
            )
        return f"- **{key}:** {val}"
    return f"- {item}"


def parse_block(word: str, block: list[str]) -> dict:
    okunus = ""
    tur = ""
    anlamlar = []
    kaliplar = []
    ornekler = []

    section = "meta"
    for l in block:
        if re.match(r"^[-─━*]+$", l) or l.startswith("# "):
            continue
        if re.match(r"^(?:###\s+)?Anlamlar$", l):
            section = "anlamlar"
            continue
        if re.match(r"^(?:###\s+)?Kalıplar$", l):
            section = "kaliplar"
            continue
        if re.match(r"^(?:###\s+)?Örnek(?:ler)?$", l):
            section = "ornek"
            continue

        if section == "meta":
            m_ok = re.match(r"^[•\-*]\s*(?:\*\*)?Okunuş:(?:\*\*)?\s*(.+)$", l)
            m_tur = re.match(r"^[•\-*]\s*(?:\*\*)?Tür:(?:\*\*)?\s*(.+)$", l)
            if m_ok:
                okunus = m_ok.group(1).strip()
            elif m_tur:
                tur = m_tur.group(1).strip()
        elif section == "anlamlar":
            item = re.sub(r"^[•\-*]\s*", "", l).strip()
            if item:
                anlamlar.append(item)
        elif section == "kaliplar":
            item = re.sub(r"^[•\-*]\s*", "", l).strip()
            if item:
                kaliplar.append(item)
        elif section == "ornek":
            item = re.sub(r"^[>│]\s*", "", l).strip()
            if item:
                ornekler.append(item)

    return {
        "word": word.strip(),
        "okunus": okunus,
        "tur": tur,
        "anlamlar": anlamlar,
        "kaliplar": kaliplar,
        "ornekler": ornekler,
    }


def parse_markdown(text: str) -> list[dict]:
    lines = [clean_line(l) for l in text.splitlines()]
    if lines and lines[-1].endswith("**") and not lines[-1].startswith("**"):
        lines[-1] = lines[-1][:-2].rstrip()

    non_empty = [(i, l) for i, l in enumerate(lines) if l]
    starts = []
    for idx_in_ne, (line_no, l) in enumerate(non_empty):
        if l.startswith("## "):
            starts.append((line_no, l[3:].strip()))
        elif (
            not l.startswith("#")
            and not l.startswith("-")
            and not l.startswith("•")
            and not l.startswith("│")
            and not l.startswith(">")
            and not re.match(r"^[-─━*]+$", l)
            and l not in ("Anlamlar", "Kalıplar", "Örnek", "<!-- Yakalama -->")
        ):
            if idx_in_ne + 1 < len(non_empty):
                nxt = non_empty[idx_in_ne + 1][1]
                if re.match(r"^[•\-*]\s*(?:\*\*)?(?:Okunuş|Tür):(?:\*\*)?", nxt):
                    starts.append((line_no, l.strip()))

    entries = []
    for k, (start_line, word) in enumerate(starts):
        end_line = starts[k + 1][0] if k + 1 < len(starts) else len(lines)
        block = [l for l in lines[start_line + 1 : end_line] if l]
        while block and (re.match(r"^[-─━*]+$", block[-1]) or block[-1].startswith("# ")):
            block.pop()
        parsed = parse_block(word, block)
        if parsed["okunus"] or parsed["tur"] or parsed["anlamlar"] or parsed["kaliplar"] or parsed["ornekler"]:
            entries.append(parsed)
    return entries


def richness_score(e: dict) -> tuple:
    return (
        1 if e["okunus"] else 0,
        1 if e["kaliplar"] else 0,
        1 if e["ornekler"] else 0,
        len(e["anlamlar"]),
        len(e["kaliplar"]),
        len(e["ornekler"]),
        sum(len(x) for x in e["anlamlar"]),
    )


def dedupe_and_merge(entries: list[dict]) -> tuple[list[dict], int]:
    grouped: dict[str, list[dict]] = {}
    for e in entries:
        key = e["word"].strip().lower()
        grouped.setdefault(key, []).append(e)

    merged = []
    dups_removed = 0
    for key, group in grouped.items():
        if len(group) > 1:
            dups_removed += len(group) - 1
        # Sort candidates by richness descending
        group_sorted = sorted(group, key=richness_score, reverse=True)
        best = dict(group_sorted[0])
        # Normalize headword to lowercase unless it starts with "What " or is an acronym
        w = best["word"].strip()
        if not (w.isupper() and len(w) <= 5):
            w = w[0].lower() + w[1:] if w else w
        best["word"] = w

        # Fill missing fields from secondary duplicates
        for other in group_sorted[1:]:
            if not best["okunus"] and other["okunus"]:
                best["okunus"] = other["okunus"]
            if not best["tur"] and other["tur"]:
                best["tur"] = other["tur"]
            if not best["kaliplar"] and other["kaliplar"]:
                best["kaliplar"] = other["kaliplar"]
            if not best["ornekler"] and other["ornekler"]:
                best["ornekler"] = other["ornekler"]
            # If secondary has extra distinct meanings (different POS), append them
            existing_lower = {re.sub(r"\W+", "", x.lower())[:25] for x in best["anlamlar"]}
            for a in other["anlamlar"]:
                sig = re.sub(r"\W+", "", a.lower())[:25]
                if sig and sig not in existing_lower and len(best["anlamlar"]) < 6:
                    best["anlamlar"].append(a)
                    existing_lower.add(sig)

        merged.append(best)

    merged.sort(key=lambda e: e["word"].lower())
    return merged, dups_removed


def render_markdown(entries: list[dict]) -> str:
    out = [
        "# İngilizce Kelime Sözlüğü",
        "",
        f"> Toplam **{len(entries)}** benzersiz kelime · Alfabetik sıralı · Hızlı arama için `apps/vocab.html`",
        "",
    ]
    for e in entries:
        out.append(f"## {e['word']}")
        if e["okunus"]:
            out.append(f"- **Okunuş:** {e['okunus']}")
        else:
            out.append("- **Okunuş:** —")
        out.append(f"- **Tür:** {e['tur'] or '—'}")
        out.append("")
        out.append("### Anlamlar")
        for a in e["anlamlar"]:
            out.append(format_kv_bullet(a, italicize_example=True))
        if e["kaliplar"]:
            out.append("")
            out.append("### Kalıplar")
            for k in e["kaliplar"]:
                out.append(format_kv_bullet(k))
        if e["ornekler"]:
            out.append("")
            out.append("### Örnek")
            for o in e["ornekler"]:
                out.append(f"> {o}")
        out.append("")
        out.append("---")
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def strip_md_inline(s: str) -> str:
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    s = re.sub(r"\*(.+?)\*", r"\1", s)
    return s


def build_html(entries: list[dict], chunks: list[dict] | None = None) -> str:
    # Compact payload: [word, ipa, pos, meanings[], phrases[], examples[]]
    payload = []
    for e in entries:
        payload.append([
            e["word"],
            "" if e["okunus"] == "—" else e["okunus"],
            "" if e["tur"] == "—" else e["tur"],
            [strip_md_inline(a) for a in e["anlamlar"]],
            [strip_md_inline(k) for k in e["kaliplar"]],
            e["ornekler"],
        ])
    data_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    data_json = data_json.replace("</", "<\\/")
    chunks_list = chunks or []
    chunks_json = json.dumps(chunks_list, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    chunks_btn_html = (
        '<button class="btn-secondary" id="chunksBtn" type="button" title="Aktif İngilizce Kalıplar (english-tracker.md)">'
        '<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/></svg>'
        '<span>Kalıplar</span></button>'
        if chunks_list
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="theme-color" content="#161311">
<title>Sözlük · {len(entries)} Kelime</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Lato:ital,wght@0,400;0,700;1,400&family=STIX+Two+Text:ital,wght@0,500;0,600;0,700;1,400&family=Source+Code+Pro:wght@400;500&display=swap" rel="stylesheet">
<script>
(function() {{
  try {{
    if (localStorage.getItem("vocab-theme") === "light") {{
      document.documentElement.setAttribute("data-theme", "light");
    }}
  }} catch (_) {{}}
}})();
</script>
<style>
  /* Warm Editorial Lexicon — Dark Theme (Default) */
  :root,
  .dark {{
    color-scheme: dark;
    --bg: #161311;
    --surface-lowest: #100E0C;
    --surface-low: #1E1B19;
    --surface-card: #221F1D;
    --surface-high: #2D2927;
    --surface-highest: #383432;
    --fg: #E9E1DD;
    --fg-variant: #D3C4B7;
    --outline: #B0A296;
    --border: #50453B;
    --border-soft: rgba(80, 69, 59, 0.58);
    --primary: #EEBD8E;
    --on-primary: #3A2204;
    --primary-hover: #C89B6E;
    --primary-border: rgba(238, 189, 142, 0.42);
    --primary-soft: rgba(238, 189, 142, 0.14);
    --error: #FFB4AB;
    --success: #A3C9A8;
    --serif: "STIX Two Text", Georgia, "Iowan Old Style", "Palatino Linotype", serif;
    --sans: "Lato", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    --mono: "Source Code Pro", ui-monospace, SFMono-Regular, Menlo, monospace;
    --ease: 100ms ease-out;
  }}

  /* Warm Editorial Lexicon — Light Theme (Paper / Ivory + Deep Ink + Warm Bronze) */
  [data-theme="light"] {{
    color-scheme: light;
    --bg: #FFF8F5;
    --surface-lowest: #FFFFFF;
    --surface-low: #FAF2EE;
    --surface-card: #F4ECE8;
    --surface-high: #EEE7E3;
    --surface-highest: #E4DAD4;
    --fg: #1E1B19;
    --fg-variant: #50453B;
    --outline: #6B5E53;
    --border: #D3C4B7;
    --border-soft: rgba(211, 196, 183, 0.72);
    --primary: #7C5730;
    --on-primary: #FFFFFF;
    --primary-hover: #644524;
    --primary-border: rgba(124, 87, 48, 0.42);
    --primary-soft: rgba(124, 87, 48, 0.10);
    --error: #BA1A1A;
    --success: #2E6B40;
  }}

  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{ height: 100%; overflow-x: clip; }}
  a:focus-visible, button:focus-visible, input:focus-visible {{
    outline: 2px solid var(--primary);
    outline-offset: 2px;
  }}
  button:active:not(:disabled) {{ transform: translateY(1px); }}
  button:disabled, button[aria-disabled="true"], input:disabled {{
    opacity: 0.48;
    cursor: not-allowed;
  }}
  @media (prefers-reduced-motion: reduce) {{
    *, *::before, *::after {{ animation-duration: 0.01ms !important; transition-duration: 0.01ms !important; }}
  }}
  body {{
    font-family: var(--sans);
    background: var(--bg);
    color: var(--fg);
    line-height: 1.55;
    -webkit-font-smoothing: antialiased;
    overflow: hidden;
  }}
  ::selection {{
    background: var(--primary-hover);
    color: var(--on-primary);
  }}
  button, input {{ font-family: inherit; }}
  .ico {{ width: 16px; height: 16px; flex-shrink: 0; }}
  .ico-lg {{ width: 18px; height: 18px; flex-shrink: 0; }}
  [hidden] {{ display: none !important; }}

  /* Shared Buttons */
  .btn-primary {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    padding: 8px 14px;
    border-radius: 6px;
    border: 1px solid transparent;
    background: var(--primary);
    color: var(--on-primary);
    font-size: 14px;
    font-weight: 700;
    letter-spacing: 0.15px;
    cursor: pointer;
    transition: background var(--ease), transform var(--ease);
  }}
  .btn-primary:hover {{ background: var(--primary-hover); }}

  .btn-secondary {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 7px;
    padding: 8px 12px;
    border-radius: 6px;
    border: 1px solid var(--border);
    background: var(--surface-high);
    color: var(--fg);
    font-size: 14px;
    font-weight: 600;
    cursor: pointer;
    transition: background var(--ease), border-color var(--ease), color var(--ease);
  }}
  .btn-secondary:hover {{ background: var(--surface-highest); border-color: var(--primary-border); }}
  .btn-secondary.active {{ background: var(--primary-soft); border-color: var(--primary); color: var(--primary); }}

  .btn-icon {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 36px;
    height: 36px;
    border-radius: 6px;
    border: 1px solid var(--border);
    background: var(--surface-high);
    color: var(--fg-variant);
    cursor: pointer;
    flex-shrink: 0;
    transition: background var(--ease), color var(--ease), border-color var(--ease);
  }}
  .btn-icon:hover {{ color: var(--fg); background: var(--surface-highest); border-color: var(--primary-border); }}

  /* Theme icon swap */
  .ico-moon {{ display: none; }}
  [data-theme="light"] .ico-sun {{ display: none; }}
  [data-theme="light"] .ico-moon {{ display: block; }}

  /* ==================== DICTIONARY SHELL ==================== */
  .app {{
    display: flex;
    height: 100vh;
    width: 100%;
    background: var(--bg);
  }}
  body.mode-srs .app {{ display: none; }}

  /* Left Sidebar */
  .sidebar {{
    width: 348px;
    flex-shrink: 0;
    height: 100vh;
    background: var(--surface-low);
    border-right: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    min-width: 0;
  }}
  .sidebar-top {{
    padding: 20px 20px 14px;
    border-bottom: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    gap: 14px;
  }}
  .sidebar-actions {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }}
  .sidebar-actions-left {{
    display: flex;
    align-items: center;
    gap: 8px;
  }}
  .search-wrap {{
    position: relative;
    display: flex;
    align-items: center;
    width: 100%;
  }}
  .search-ico {{
    position: absolute;
    left: 11px;
    width: 16px;
    height: 16px;
    color: var(--outline);
    pointer-events: none;
  }}
  #search {{
    width: 100%;
    padding: 9px 12px 9px 36px;
    border-radius: 6px;
    border: 1px solid var(--border);
    background: var(--surface-lowest);
    color: var(--fg);
    font-size: 14px;
    outline: none;
    transition: border-color var(--ease), box-shadow var(--ease);
  }}
  #search::placeholder {{ color: var(--outline); }}
  #search:focus {{
    border-color: var(--primary);
    box-shadow: 0 0 0 2px var(--primary-soft);
  }}
  .sidebar-meta {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    font-size: 12px;
    color: var(--fg-variant);
  }}
  .stats-num {{
    font-weight: 600;
    letter-spacing: 0.3px;
    font-variant-numeric: tabular-nums;
  }}
  .nav-hint {{
    font-family: var(--mono);
    font-size: 12px;
    color: var(--outline);
  }}
  .mobile-list-btn {{
    display: none;
    align-items: center;
    gap: 6px;
    padding: 4px 9px;
    border-radius: 4px;
    border: 1px solid var(--border);
    background: var(--surface-high);
    color: var(--primary);
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
  }}

  /* Word List */
  .word-list {{
    flex: 1;
    overflow-y: auto;
    padding: 12px 14px 28px;
    display: flex;
    flex-direction: column;
    gap: 4px;
  }}
  .word-list::-webkit-scrollbar,
  .pane-scroll::-webkit-scrollbar,
  .srs-main::-webkit-scrollbar {{ width: 8px; }}
  .word-list::-webkit-scrollbar-thumb,
  .pane-scroll::-webkit-scrollbar-thumb,
  .srs-main::-webkit-scrollbar-thumb {{
    background: var(--surface-highest);
    border-radius: 99px;
    border: 2px solid transparent;
    background-clip: content-box;
  }}
  .letter-sep {{
    position: sticky;
    top: -12px;
    z-index: 2;
    background: var(--surface-low);
    color: var(--primary);
    font-family: var(--serif);
    font-size: 15px;
    font-weight: 700;
    padding: 8px 8px 5px;
    margin-bottom: 4px;
    border-bottom: 1px solid var(--border-soft);
  }}
  .w-item {{
    padding: 10px 14px;
    border-radius: 8px;
    border: 1px solid transparent;
    cursor: pointer;
    display: flex;
    flex-direction: column;
    gap: 2px;
    transition: background var(--ease), border-color var(--ease);
  }}
  .w-item:hover {{ background: var(--surface-card); }}
  .w-item.active {{
    background: var(--surface-high);
    border-color: var(--primary-border);
  }}
  .w-item-head {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }}
  .w-item-title {{
    font-family: var(--serif);
    font-size: 18px;
    font-weight: 700;
    line-height: 1.35;
    color: var(--fg);
  }}
  .w-item.active .w-item-title {{ color: var(--primary); }}
  .w-item-dot {{
    display: none;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--primary);
    flex-shrink: 0;
  }}
  .w-item.active .w-item-dot {{ display: inline-block; }}
  .w-item-sub {{
    font-size: 14px;
    color: var(--fg-variant);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }}
  .w-item.active .w-item-sub {{ color: var(--fg); }}
  .more-btn {{
    width: 100%;
    margin-top: 10px;
    padding: 9px 12px;
    border-radius: 6px;
    border: 1px solid var(--border);
    background: var(--surface-card);
    color: var(--fg-variant);
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
    transition: border-color var(--ease), color var(--ease);
  }}
  .more-btn:hover {{ border-color: var(--primary); color: var(--fg); }}

  /* Right Reading Pane */
  .pane {{
    flex: 1;
    min-width: 0;
    height: 100vh;
    display: flex;
    flex-direction: column;
    background: var(--bg);
  }}
  .pane-scroll {{
    flex: 1;
    overflow-y: auto;
    padding: 52px 48px 56px;
    display: flex;
    flex-direction: column;
  }}
  .article {{
    width: 100%;
    max-width: 680px;
    margin: auto;
    display: flex;
    flex-direction: column;
    gap: 28px;
  }}
  .word-header {{
    display: flex;
    flex-direction: column;
    gap: 14px;
    padding-bottom: 22px;
    border-bottom: 1px solid var(--border);
  }}
  .headword {{
    font-family: var(--serif);
    font-size: 48px;
    font-weight: 700;
    line-height: 1.15;
    letter-spacing: -0.5px;
    color: var(--fg);
  }}
  .meta-line {{
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 12px;
  }}
  .ipa {{
    font-family: var(--mono);
    font-size: 14px;
    color: var(--primary);
  }}
  .meta-sep {{ color: var(--outline); }}
  .pos {{
    padding: 2px 10px;
    border-radius: 4px;
    background: var(--surface-high);
    border: 1px solid var(--border);
    font-size: 12px;
    font-weight: 600;
    font-style: italic;
    color: var(--fg-variant);
  }}
  .speak {{
    margin-left: auto;
    display: inline-flex;
    align-items: center;
    gap: 7px;
    padding: 6px 12px;
    border-radius: 6px;
    border: 1px solid var(--border);
    background: var(--surface-card);
    color: var(--fg);
    font-size: 14px;
    font-weight: 600;
    cursor: pointer;
    transition: background var(--ease), border-color var(--ease);
  }}
  .speak:hover {{ background: var(--surface-high); border-color: var(--primary-border); }}
  .speak .ico {{ color: var(--primary); }}

  .section {{
    display: flex;
    flex-direction: column;
    gap: 10px;
  }}
  .section + .section {{
    padding-top: 22px;
    border-top: 1px solid var(--border-soft);
  }}
  .sec-title {{
    font-size: 12px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: var(--primary);
  }}
  .meanings {{
    list-style: none;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }}
  .meanings li {{
    font-size: 17px;
    line-height: 1.65;
    color: var(--fg);
  }}
  .meanings.multi li {{
    padding-left: 18px;
    position: relative;
  }}
  .meanings.multi li::before {{
    content: "";
    position: absolute;
    left: 0;
    top: 12px;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--primary);
  }}
  .phrases {{
    list-style: none;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }}
  .phrases li {{
    padding: 12px 16px;
    border-radius: 8px;
    background: var(--surface-low);
    border: 1px solid var(--border-soft);
    font-size: 16px;
    line-height: 1.55;
    color: var(--fg);
  }}
  .phrases .p-key {{
    font-family: var(--serif);
    font-weight: 700;
    color: var(--fg);
  }}
  .example {{
    border-left: 2px solid var(--primary-border);
    padding: 2px 0 2px 22px;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }}
  .example .en {{
    font-family: var(--serif);
    font-size: 22px;
    font-weight: 600;
    font-style: italic;
    line-height: 1.45;
    color: var(--fg);
  }}
  .example .tr {{
    font-size: 14px;
    line-height: 1.55;
    color: var(--fg-variant);
  }}
  .pane-footer {{
    padding: 14px 40px;
    border-top: 1px solid var(--border-soft);
    background: var(--surface-lowest);
    text-align: center;
    font-family: var(--mono);
    font-size: 12px;
    color: var(--outline);
  }}

  /* ==================== FOCUSED SRS VIEW ==================== */
  .srs-shell {{
    display: none;
    min-height: 100vh;
    height: 100vh;
    flex-direction: column;
    justify-content: space-between;
    background: var(--bg);
    color: var(--fg);
  }}
  body.mode-srs .srs-shell {{ display: flex; }}

  .srs-header {{
    width: 100%;
    border-bottom: 1px solid var(--border);
    background: var(--surface-low);
    flex-shrink: 0;
  }}
  .srs-header-inner {{
    max-width: 920px;
    margin: 0 auto;
    padding: 16px 32px;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }}
  .srs-top-row {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    flex-wrap: wrap;
  }}
  .srs-brand {{
    display: flex;
    align-items: center;
    gap: 12px;
  }}
  .srs-brand h1 {{
    font-family: var(--serif);
    font-size: 20px;
    font-weight: 700;
    color: var(--fg);
  }}
  .srs-counter-badge {{
    padding: 3px 10px;
    border-radius: 6px;
    background: var(--surface-high);
    border: 1px solid var(--border);
    font-family: var(--mono);
    font-size: 12px;
    color: var(--primary);
    font-variant-numeric: tabular-nums;
  }}
  .srs-controls {{
    display: flex;
    align-items: center;
    gap: 16px;
    flex-wrap: wrap;
  }}
  .srs-summary {{
    display: flex;
    align-items: center;
    gap: 10px;
    font-size: 12px;
    font-weight: 600;
    color: var(--fg-variant);
    font-variant-numeric: tabular-nums;
  }}
  .srs-remaining {{ color: var(--primary); }}
  .srs-size-group {{
    display: inline-flex;
    align-items: center;
    padding: 2px;
    border-radius: 6px;
    background: var(--surface-lowest);
    border: 1px solid var(--border);
  }}
  .srs-pill {{
    padding: 4px 10px;
    border: none;
    border-radius: 4px;
    background: transparent;
    color: var(--fg-variant);
    font-family: var(--mono);
    font-size: 12px;
    cursor: pointer;
    font-variant-numeric: tabular-nums;
    transition: background var(--ease), color var(--ease);
  }}
  .srs-pill:hover {{ color: var(--fg); }}
  .srs-pill.active {{
    background: var(--primary);
    color: var(--on-primary);
    font-weight: 600;
  }}
  .srs-progress-track {{
    width: 100%;
    height: 6px;
    border-radius: 999px;
    background: var(--surface-highest);
    overflow: hidden;
  }}
  .srs-progress-fill {{
    height: 100%;
    border-radius: 999px;
    background: var(--primary);
    transition: width 220ms cubic-bezier(0.2, 0, 0, 1);
  }}

  .srs-main {{
    flex: 1;
    overflow-y: auto;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 32px 24px;
  }}
  .srs-card {{
    width: 100%;
    max-width: 680px;
    background: var(--surface-card);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 32px;
    display: flex;
    flex-direction: column;
    gap: 24px;
  }}
  .srs-card-head {{
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 16px;
    padding-bottom: 20px;
    border-bottom: 1px solid var(--border);
  }}
  .srs-card-head-left {{
    display: flex;
    flex-direction: column;
    gap: 10px;
  }}
  .srs-card .speak {{ margin-left: 0; flex-shrink: 0; }}
  .srs-answer {{
    display: flex;
    flex-direction: column;
    gap: 18px;
  }}
  .srs-primary-meaning {{
    font-family: var(--serif);
    font-size: 24px;
    font-weight: 600;
    line-height: 1.35;
    color: var(--fg);
  }}
  .srs-extra-meanings {{
    list-style: none;
    display: flex;
    flex-direction: column;
    gap: 6px;
    font-size: 15px;
    color: var(--fg-variant);
  }}
  .srs-card .example .en {{
    font-family: var(--sans);
    font-size: 17px;
    font-weight: 400;
    font-style: italic;
    line-height: 1.6;
  }}
  .srs-prompt-area {{
    padding: 18px 0 4px;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 12px;
    text-align: center;
  }}
  .srs-prompt-hint {{
    font-size: 14px;
    color: var(--outline);
  }}
  .srs-grade-grid {{
    padding-top: 18px;
    border-top: 1px solid var(--border);
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 14px;
  }}
  .srs-grade-btn {{
    padding: 13px 18px;
    border-radius: 8px;
    font-size: 14px;
    font-weight: 700;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    cursor: pointer;
    transition: background var(--ease), border-color var(--ease);
  }}
  .srs-grade-btn.again {{
    background: var(--surface-high);
    border: 1px solid var(--border);
    color: var(--fg);
  }}
  .srs-grade-btn.again:hover {{ background: var(--surface-highest); border-color: var(--error); }}
  .srs-grade-btn.again .ico-lg {{ color: var(--error); }}
  .srs-grade-btn.good {{
    background: var(--primary);
    border: 1px solid transparent;
    color: var(--on-primary);
  }}
  .srs-grade-btn.good:hover {{ background: var(--primary-hover); }}

  .srs-done-actions {{
    display: flex;
    gap: 12px;
    flex-wrap: wrap;
    padding-top: 8px;
  }}
  .srs-mobile-bar {{
    display: none;
  }}

  /* ==================== ACTIVE CHUNKS VIEW ==================== */
  .chunk-card {{
    padding: 22px;
    border: 1px solid var(--border);
    border-radius: 12px;
    background: var(--surface-card);
    display: flex;
    flex-direction: column;
    gap: 14px;
  }}
  .chunk-input {{
    width: 100%;
    padding: 10px 14px;
    border-radius: 6px;
    border: 1px solid var(--border);
    background: var(--surface-lowest);
    color: var(--fg);
    font-size: 15px;
    outline: none;
  }}
  .chunk-input:focus {{ border-color: var(--primary); }}
  .chunk-row {{
    padding: 10px 14px;
    border-radius: 8px;
    cursor: pointer;
    border: 1px solid var(--border-soft);
    background: var(--surface-low);
    display: flex;
    justify-content: space-between;
    gap: 12px;
    font-size: 14px;
    transition: border-color var(--ease), background var(--ease);
  }}
  .chunk-row:hover {{ background: var(--surface-card); }}
  .chunk-row.active {{ border-color: var(--primary); background: var(--surface-high); }}

  /* ==================== MOBILE (<= 780px) ==================== */
  @media (max-width: 780px) {{
    body {{ overflow: auto; }}
    .app {{
      flex-direction: column;
      height: auto;
      min-height: 100vh;
    }}
    .sidebar {{
      width: 100%;
      height: auto;
      border-right: none;
      border-bottom: 1px solid var(--border);
      position: sticky;
      top: 0;
      z-index: 20;
    }}
    .sidebar-top {{
      padding: 12px 14px;
      gap: 10px;
    }}
    .sidebar-actions {{
      order: 2;
    }}
    .search-wrap {{ order: 1; }}
    .sidebar-meta {{ order: 3; }}
    .nav-hint {{ display: none; }}
    .mobile-list-btn {{ display: inline-flex; }}
    .word-list {{
      max-height: 44vh;
      padding: 8px 12px 14px;
      border-top: 1px solid var(--border-soft);
    }}
    .word-list.mobile-collapsed {{ display: none; }}
    .w-item {{
      flex-direction: row;
      align-items: baseline;
      justify-content: space-between;
      gap: 12px;
      padding: 8px 10px;
    }}
    .w-item-title {{ font-size: 15px; flex-shrink: 0; }}
    .w-item-sub {{ text-align: right; font-size: 13px; }}
    .w-item-dot {{ display: none !important; }}
    .pane {{
      height: auto;
      min-height: 60vh;
    }}
    .pane-scroll {{
      padding: 24px 18px 44px;
      overflow: visible;
    }}
    .article {{ margin: 0 auto; gap: 22px; }}
    .headword {{ font-size: 32px; letter-spacing: -0.25px; }}
    .example .en {{ font-size: 18px; }}
    .pane-footer {{ display: none; }}

    /* Mobile SRS */
    .srs-shell {{ height: auto; min-height: 100vh; }}
    .srs-header {{ position: sticky; top: 0; z-index: 20; }}
    .srs-header-inner {{ padding: 12px 16px; gap: 10px; }}
    .srs-controls {{ width: 100%; justify-content: space-between; gap: 8px; }}
    .srs-main {{ padding: 18px 14px 24px; align-items: stretch; }}
    .srs-card {{ padding: 20px; gap: 18px; }}
    .srs-card .srs-grade-grid,
    .srs-card .srs-prompt-area {{ display: none; }}
    .srs-primary-meaning {{ font-size: 20px; }}
    .srs-mobile-bar {{
      display: block;
      position: sticky;
      bottom: 0;
      z-index: 20;
      padding: 12px 16px;
      border-top: 1px solid var(--border);
      background: var(--surface-low);
    }}
    .srs-mobile-bar .srs-grade-grid {{
      padding-top: 0;
      border-top: none;
      gap: 10px;
    }}
    .srs-mobile-bar .srs-grade-btn {{ padding: 14px 12px; }}
    .srs-mobile-bar .btn-primary {{ width: 100%; padding: 14px 16px; }}
    .srs-shell .pane-footer {{ display: none; }}
  }}
</style>
</head>
<body>
<!-- Dictionary Shell -->
<div class="app" id="dictShell">
  <aside class="sidebar">
    <div class="sidebar-top">
      <div class="sidebar-actions">
        <div class="sidebar-actions-left">
          <button class="btn-primary" id="reviewBtn" type="button" title="Günlük Tekrar (SRS)">
            <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="5" width="14" height="16" rx="2"/><path d="M7 3h11a2 2 0 0 1 2 2v13"/></svg>
            <span>Tekrar</span>
          </button>
          {chunks_btn_html}
        </div>
        <button class="btn-icon theme-toggle-btn" id="themeBtn" type="button" aria-label="Tema değiştir" title="Açık / Koyu Tema">
          <svg class="ico-lg ico-sun" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>
          <svg class="ico-lg ico-moon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/></svg>
        </button>
      </div>

      <div class="search-wrap">
        <svg class="search-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/></svg>
        <input id="search" type="search" placeholder="Kelime veya anlam ara" aria-label="Kelime veya anlam ara" autocomplete="off" autofocus>
      </div>

      <div class="sidebar-meta">
        <span class="stats-num" id="stats">{len(entries)} kelime</span>
        <span class="nav-hint">↑ ↓ gezin</span>
        <button class="mobile-list-btn" id="mobileListBtn" type="button" aria-expanded="false" aria-controls="wordList">
          <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/></svg>
          <span>Kelime Listesi</span>
        </button>
      </div>
    </div>

    <nav aria-label="Kelime listesi" class="word-list mobile-collapsed" id="wordList"></nav>
  </aside>

  <main class="pane">
    <div class="pane-scroll">
      <article class="article" id="detail"></article>
    </div>
    <footer class="pane-footer">
      Kısayollar: / ara · ↑ ↓ önceki/sonraki kelime
    </footer>
  </main>
</div>

<!-- Focused SRS Shell -->
<div class="srs-shell" id="srsShell" aria-label="Günlük Tekrar">
  <header class="srs-header">
    <div class="srs-header-inner">
      <div class="srs-top-row">
        <div class="srs-brand">
          <h1>Günlük Tekrar</h1>
          <span class="srs-counter-badge" id="srsCounter">0 / 10</span>
        </div>

        <div class="srs-controls">
          <div class="srs-summary">
            <span id="srsLearned">Öğrenilen: 0 / {len(entries)}</span>
            <span class="meta-sep" aria-hidden="true">·</span>
            <span class="srs-remaining" id="srsRemaining">Kalan: 0</span>
          </div>

          <div class="srs-size-group" id="srsSizes" role="group" aria-label="Oturum boyutu">
            <button type="button" class="srs-pill" data-srs-n="5">5</button>
            <button type="button" class="srs-pill active" data-srs-n="10">10</button>
            <button type="button" class="srs-pill" data-srs-n="20">20</button>
          </div>

          <button type="button" class="btn-secondary" id="srsExitBtn">
            <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m12 19-7-7 7-7"/><path d="M19 12H5"/></svg>
            <span>Sözlük</span>
          </button>

          <button class="btn-icon theme-toggle-btn" id="srsThemeBtn" type="button" aria-label="Tema değiştir" title="Açık / Koyu Tema">
            <svg class="ico-lg ico-sun" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>
            <svg class="ico-lg ico-moon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/></svg>
          </button>
        </div>
      </div>

      <div class="srs-progress-track" role="progressbar" id="srsProgressBar" aria-valuenow="0" aria-valuemin="0" aria-valuemax="100">
        <div class="srs-progress-fill" id="srsProgressFill" style="width:0%"></div>
      </div>
    </div>
  </header>

  <main class="srs-main">
    <section class="srs-card" id="srsCard"></section>
  </main>

  <div class="srs-mobile-bar" id="srsMobileBar"></div>

  <footer class="pane-footer">
    Kısayollar: Space anlamı göster · 1 tekrar sor · 2 bildim · Esc sözlüğe dön
  </footer>
</div>

<script>
const RAW = {data_json};
const CHUNKS = {chunks_json};
const norm = s => (s || "").replace(/İ/g, "i").toLowerCase().replace(/\u0307/g, "")
  .replace(/ı/g, "i").replace(/ş/g, "s")
  .replace(/ğ/g, "g").replace(/ü/g, "u").replace(/ö/g, "o").replace(/ç/g, "c");

const DATA = RAW.map(r => ({{
  w: r[0], ipa: r[1], pos: r[2], m: r[3], p: r[4], ex: r[5],
  wNorm: norm(r[0]),
  blob: norm([r[0], ...r[3], ...r[4], ...r[5]].join(" "))
}}));

let filtered = DATA;
let selectedIdx = 0;
let shown = 0;
const PAGE = 120;

const searchEl = document.getElementById("search");
const listEl = document.getElementById("wordList");
const detailEl = document.getElementById("detail");
const statsEl = document.getElementById("stats");
const reviewBtn = document.getElementById("reviewBtn");
const chunksBtn = document.getElementById("chunksBtn");
const mobileListBtn = document.getElementById("mobileListBtn");

const srsCounterEl = document.getElementById("srsCounter");
const srsLearnedEl = document.getElementById("srsLearned");
const srsRemainingEl = document.getElementById("srsRemaining");
const srsProgressBarEl = document.getElementById("srsProgressBar");
const srsProgressFillEl = document.getElementById("srsProgressFill");
const srsCardEl = document.getElementById("srsCard");
const srsMobileBarEl = document.getElementById("srsMobileBar");
const srsExitBtn = document.getElementById("srsExitBtn");

const ICO_SPEAK = '<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14"/></svg>';
const ICO_REFRESH = '<svg class="ico-lg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/></svg>';
const ICO_CHECK = '<svg class="ico-lg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>';

const esc = s => String(s || "").replace(/[&<>"]/g, ch => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}}[ch]));

function setMobileDrawer(open) {{
  if (!mobileListBtn) return;
  listEl.classList.toggle("mobile-collapsed", !open);
  mobileListBtn.setAttribute("aria-expanded", open ? "true" : "false");
}}
if (mobileListBtn) {{
  mobileListBtn.onclick = () => {{
    const isCollapsed = listEl.classList.contains("mobile-collapsed");
    setMobileDrawer(isCollapsed);
  }};
}}

function toggleTheme() {{
  const light = document.documentElement.getAttribute("data-theme") === "light";
  if (light) {{
    document.documentElement.removeAttribute("data-theme");
    try {{ localStorage.setItem("vocab-theme", "dark"); }} catch (_) {{}}
  }} else {{
    document.documentElement.setAttribute("data-theme", "light");
    try {{ localStorage.setItem("vocab-theme", "light"); }} catch (_) {{}}
  }}
}}
document.querySelectorAll(".theme-toggle-btn").forEach(btn => {{ btn.onclick = toggleTheme; }});

const _audioCache = new Map();
const _audioEl = new Audio();
_audioEl.preload = "auto";
const _prefetchEl = new Audio();
_prefetchEl.preload = "auto";
let _prefetchTimer = null;

function _speakTTS(word, rate = 0.92) {{
  if (!("speechSynthesis" in window)) return;
  window.speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(word);
  u.lang = "en-US";
  u.rate = rate;
  window.speechSynthesis.speak(u);
}}

function _audioCandidates(clean) {{
  const urls = [];
  if (!clean.includes(" ")) {{
    urls.push(`https://ssl.gstatic.com/dictionary/static/sounds/20200429/${{encodeURIComponent(clean)}}--_us_1.mp3`);
  }}
  urls.push(`https://dict.youdao.com/dictvoice?audio=${{encodeURIComponent(clean)}}&type=2`);
  return urls;
}}

function prefetchAudio(word) {{
  const clean = String(word || "").trim().toLowerCase();
  if (!clean || _audioCache.has(clean)) return;
  clearTimeout(_prefetchTimer);
  _prefetchTimer = setTimeout(() => {{
    const urls = _audioCandidates(clean);
    let idx = 0;
    const tryNext = () => {{
      if (idx >= urls.length) return;
      const u = urls[idx++];
      _prefetchEl.oncanplaythrough = () => {{
        _audioCache.set(clean, u);
        _prefetchEl.oncanplaythrough = null;
        _prefetchEl.onerror = null;
      }};
      _prefetchEl.onerror = tryNext;
      _prefetchEl.src = u;
      _prefetchEl.load();
    }};
    tryNext();
  }}, 150);
}}

function _playAudio(url) {{
  return new Promise((resolve) => {{
    let settled = false;
    const done = (ok) => {{
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      _audioEl.onplaying = null;
      _audioEl.onerror = null;
      resolve(ok);
    }};
    const timer = setTimeout(() => done(false), 3500);
    _audioEl.onplaying = () => done(true);
    _audioEl.onerror = () => done(false);
    try {{
      _audioEl.pause();
      _audioEl.src = url;
      const p = _audioEl.play();
      if (p && typeof p.catch === "function") p.catch(() => done(false));
    }} catch (_) {{
      done(false);
    }}
  }});
}}

async function speak(word) {{
  _audioEl.pause();
  const clean = String(word || "").trim().toLowerCase();
  if (!clean) return;

  const cached = _audioCache.get(clean);
  if (cached && await _playAudio(cached)) return;

  for (const url of _audioCandidates(clean)) {{
    if (url === cached) continue;
    if (await _playAudio(url)) {{
      _audioCache.set(clean, url);
      return;
    }}
  }}
  _speakTTS(word);
}}

function formatPhrase(line) {{
  const i = line.indexOf(":");
  if (i > 0 && i < 55) {{
    return `<span class="p-key">${{esc(line.slice(0, i))}}</span> — ${{esc(line.slice(i + 1).trim())}}`;
  }}
  return esc(line);
}}

/* ==================== ACTIVE CHUNKS ==================== */
let chunksMode = false;
let chunkIdx = 0;
let chunkRevealed = false;
let chunkShowAll = false;

const CHUNK_TRAPS = [
  [/\\bfor\\s+\\w+ing\\b/i, "Amaç için 'for + -ing' yerine 'to + V1' kullan."],
  [/\\bwant\\s+(?!to\\b|a\\b|an\\b|the\\b|some\\b|this\\b|that\\b|it\\b|you\\b|me\\b|my\\b)[a-z]+/i, "'want' + fiil arasına 'to' koy (want to go)."],
  [/\\bdespite\\s+of\\b/i, "'despite of' yanlış → 'even though + cümle'."],
  [/\\bin\\s+these\\s+days\\b/i, "'in these days' değil → sadece 'these days'."],
  [/\\bmakes?\\s+tired\\s+me\\b/i, "Sıra: 'makes me tired'."],
  [/\\btired\\s+by\\b/i, "'tired by' değil → 'tired of'."],
];

function activeChunkList() {{
  const list = chunkShowAll ? CHUNKS : CHUNKS.filter(c => !c.ok);
  return list.length ? list : CHUNKS;
}}

function renderChunks() {{
  const list = activeChunkList();
  if (!list.length) {{
    detailEl.innerHTML = `<section class="section"><div class="sec-title">Aktif Kalıplar</div><p style="color:var(--fg-variant)">english-tracker.md içinde kalıp bulunamadı.</p></section>`;
    return;
  }}
  if (chunkIdx >= list.length) chunkIdx = 0;
  const cur = list[chunkIdx];
  const pendingCount = CHUNKS.filter(c => !c.ok).length;
  const masteredCount = CHUNKS.length - pendingCount;
  const bumpCmd = `chunk bump "${{cur.c.replace(/"/g, '\\"')}}"`;
  detailEl.innerHTML = `
    <section class="section">
      <div class="sec-title">Aktif Kalıp Pratiği · ${{pendingCount}} bekleyen · ${{masteredCount}} mezun</div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin:6px 0 8px;">
        <button class="btn-secondary" id="chkToggleAll" type="button">${{chunkShowAll ? "Sadece Bekleyenler" : "Mezunları da Göster"}}</button>
        <button class="btn-secondary" id="chkPrev" type="button">← Önceki</button>
        <button class="btn-secondary" id="chkNext" type="button">Sonraki →</button>
        <button class="btn-secondary" id="chkExit" type="button">Sözlüğe Dön</button>
      </div>
      <div class="chunk-card">
        <div style="color:var(--outline);font-size:12px;font-family:var(--mono);">#${{chunkIdx + 1}} / ${{list.length}} · Durum: <strong style="color:var(--primary)">${{esc(cur.s)}}</strong></div>
        <div style="font-family:var(--serif);font-size:24px;font-weight:600;line-height:1.35;">${{esc(cur.m)}}</div>
        <input id="chkInput" class="chunk-input" type="text" placeholder="Bu kalıpla kendi İngilizce cümleni yaz" aria-label="Bu kalıpla kendi İngilizce cümleni yaz">
        <div id="chkHints" style="font-size:13px;color:var(--primary);"></div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button class="btn-primary" id="chkReveal" type="button">${{chunkRevealed ? "Gizle" : "Kalıbı Göster"}}</button>
        </div>
        ${{chunkRevealed ? `
          <div style="padding-top:14px;border-top:1px solid var(--border);display:flex;flex-direction:column;gap:8px;">
            <div style="font-family:var(--serif);font-size:20px;font-weight:700;color:var(--primary);">${{esc(cur.c)}}</div>
            <div style="font-style:italic;color:var(--fg);">${{esc(cur.ex)}}</div>
            <div style="font-size:12px;color:var(--outline);font-family:var(--mono);">Terminalde ilerlet: <code>${{esc(bumpCmd)}}</code></div>
          </div>
        ` : ""}}
      </div>
      <div style="margin-top:8px;display:grid;gap:6px;">
        ${{list.map((c, idx) => `
          <div class="chunk-row${{idx === chunkIdx ? " active" : ""}}" data-cidx="${{idx}}">
            <span><strong style="font-family:var(--serif)">${{esc(c.c)}}</strong> — ${{esc(c.m)}}</span>
            <span style="color:var(--outline);white-space:nowrap;font-family:var(--mono);font-size:12px;">${{esc(c.s)}}</span>
          </div>
        `).join("")}}
      </div>
    </section>
  `;
  const inp = document.getElementById("chkInput");
  const hintsEl = document.getElementById("chkHints");
  if (inp) {{
    inp.addEventListener("input", () => {{
      const val = inp.value;
      const hits = CHUNK_TRAPS.filter(([re]) => re.test(val)).map(([, msg]) => "⚠ " + msg);
      hintsEl.innerHTML = hits.join("<br>");
    }});
  }}
  document.getElementById("chkReveal").onclick = () => {{ chunkRevealed = !chunkRevealed; renderChunks(); }};
  document.getElementById("chkNext").onclick = () => {{ chunkIdx = (chunkIdx + 1) % list.length; chunkRevealed = false; renderChunks(); }};
  document.getElementById("chkPrev").onclick = () => {{ chunkIdx = (chunkIdx - 1 + list.length) % list.length; chunkRevealed = false; renderChunks(); }};
  document.getElementById("chkToggleAll").onclick = () => {{ chunkShowAll = !chunkShowAll; chunkIdx = 0; chunkRevealed = false; renderChunks(); }};
  document.getElementById("chkExit").onclick = exitChunks;
  detailEl.querySelectorAll("[data-cidx]").forEach(el => {{
    el.onclick = () => {{ chunkIdx = Number(el.dataset.cidx); chunkRevealed = false; renderChunks(); }};
  }});
}}

function openChunks() {{
  if (reviewMode) exitReview();
  chunksMode = true;
  if (chunksBtn) chunksBtn.classList.add("active");
  chunkRevealed = false;
  setMobileDrawer(false);
  renderChunks();
}}
function exitChunks() {{
  chunksMode = false;
  if (chunksBtn) chunksBtn.classList.remove("active");
  showDetail(selectedIdx);
}}
if (chunksBtn) chunksBtn.addEventListener("click", () => chunksMode ? exitChunks() : openChunks());

/* ==================== FOCUSED SRS ==================== */
const SRS_KEY = "vocab-srs-v1";
const SRS_INTERVALS = [1, 3, 7, 14, 30];
let reviewMode = false;
let srsSize = 10;
let srsQueue = [];
let srsDone = 0;
let srsRevealed = false;

function todayStr(offsetDays = 0) {{
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  return d.toISOString().slice(0, 10);
}}
function loadSrs() {{
  try {{ return JSON.parse(localStorage.getItem(SRS_KEY) || "{{}}") || {{}}; }} catch (_) {{ return {{}}; }}
}}
function saveSrs(map) {{
  try {{ localStorage.setItem(SRS_KEY, JSON.stringify(map)); }} catch (_) {{}}
}}
function buildSrsQueue(size) {{
  const srs = loadSrs();
  const today = todayStr();
  const due = [];
  const unseen = [];
  for (const item of DATA) {{
    const rec = srs[item.wNorm];
    if (!rec) unseen.push(item);
    else if ((rec.due || "") <= today) due.push(item);
  }}
  const shuffle = arr => {{
    for (let i = arr.length - 1; i > 0; i--) {{
      const j = Math.floor(Math.random() * (i + 1));
      [arr[i], arr[j]] = [arr[j], arr[i]];
    }}
    return arr;
  }};
  return [...shuffle(due), ...shuffle(unseen)].slice(0, size);
}}
function countMastered() {{
  const srs = loadSrs();
  return Object.values(srs).filter(r => r && r.box >= 1).length;
}}

function startReview(size = srsSize) {{
  if (chunksMode) exitChunks();
  srsSize = size;
  reviewMode = true;
  document.body.classList.add("mode-srs");
  srsQueue = buildSrsQueue(srsSize);
  srsDone = 0;
  srsRevealed = false;
  renderReview();
}}
function exitReview() {{
  reviewMode = false;
  document.body.classList.remove("mode-srs");
  showDetail(selectedIdx);
}}
function gradeCard(knew) {{
  const item = srsQueue.shift();
  if (!item) return;
  const srs = loadSrs();
  const cur = srs[item.wNorm] || {{ box: 0 }};
  if (knew) {{
    const nextBox = Math.min((cur.box || 0) + 1, SRS_INTERVALS.length - 1);
    srs[item.wNorm] = {{ box: nextBox, due: todayStr(SRS_INTERVALS[nextBox]) }};
    srsDone++;
  }} else {{
    srs[item.wNorm] = {{ box: 0, due: todayStr(0) }};
    srsQueue.push(item);
  }}
  saveSrs(srs);
  srsRevealed = false;
  renderReview();
}}

function wireSrsActions() {{
  const sp = document.getElementById("srsSpeakBtn");
  if (sp && srsQueue[0]) {{
    sp.onclick = () => speak(srsQueue[0].w);
    prefetchAudio(srsQueue[0].w);
  }}

  document.querySelectorAll("[data-srs-action]").forEach(btn => {{
    btn.onclick = () => {{
      const act = btn.dataset.srsAction;
      if (act === "reveal") {{ srsRevealed = true; renderReview(); }}
      else if (act === "forgot") gradeCard(false);
      else if (act === "knew") gradeCard(true);
      else if (act === "again") startReview(srsSize);
      else if (act === "exit") exitReview();
    }};
  }});
}}

function renderReview() {{
  const total = srsDone + srsQueue.length;
  const remaining = srsQueue.length;
  const mastered = countMastered();
  const pct = total ? Math.round((srsDone / total) * 100) : 100;

  srsCounterEl.textContent = `${{srsDone}} / ${{total}}`;
  srsLearnedEl.textContent = `Öğrenilen: ${{mastered}} / ${{DATA.length}}`;
  srsRemainingEl.textContent = `Kalan: ${{remaining}}`;
  srsProgressBarEl.setAttribute("aria-valuenow", String(pct));
  srsProgressFillEl.style.width = `${{pct}}%`;

  document.querySelectorAll("#srsSizes [data-srs-n]").forEach(btn => {{
    const active = Number(btn.dataset.srsN) === srsSize;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", active ? "true" : "false");
  }});

  if (!srsQueue.length) {{
    srsCardEl.innerHTML = `
      <div class="srs-card-head">
        <div class="srs-card-head-left">
          <h2 class="headword">Bugünkü tekrar tamam!</h2>
          <p style="color:var(--fg-variant);font-size:16px;">${{srsDone}} kelime gözden geçirildi. Toplam öğrenilen: <strong style="color:var(--primary)">${{mastered}} / ${{DATA.length}}</strong>.</p>
        </div>
      </div>
      <div class="srs-done-actions">
        <button type="button" class="btn-primary" data-srs-action="again">Yeni Set Başlat (${{srsSize}})</button>
        <button type="button" class="btn-secondary" data-srs-action="exit">Sözlüğe Dön</button>
      </div>
    `;
    srsMobileBarEl.innerHTML = `<button type="button" class="btn-primary" data-srs-action="again">Yeni Set Başlat (${{srsSize}})</button>`;
    wireSrsActions();
    return;
  }}

  const item = srsQueue[0];
  const primaryMeaning = item.m[0] || "";
  const extraMeanings = item.m.slice(1);
  const extraHtml = extraMeanings.length
    ? `<ul class="srs-extra-meanings">${{extraMeanings.map(x => `<li>• ${{esc(x)}}</li>`).join("")}}</ul>`
    : "";
  const phrasesHtml = item.p.length
    ? `<ul class="phrases">${{item.p.map(x => `<li>${{formatPhrase(x)}}</li>`).join("")}}</ul>`
    : "";
  let exHtml = "";
  if (item.ex.length) {{
    const lines = item.ex.map(l =>
      l.startsWith("(") ? `<span class="tr">${{esc(l)}}</span>` : `<div class="en">${{esc(l)}}</div>`
    ).join("");
    exHtml = `<blockquote class="example">${{lines}}</blockquote>`;
  }}

  const gradeButtonsHtml = `
    <div class="srs-grade-grid">
      <button type="button" class="srs-grade-btn again" data-srs-action="forgot">${{ICO_REFRESH}}<span>Tekrar Sor (1)</span></button>
      <button type="button" class="srs-grade-btn good" data-srs-action="knew">${{ICO_CHECK}}<span>Bildim (2)</span></button>
    </div>
  `;

  srsCardEl.innerHTML = `
    <div class="srs-card-head">
      <div class="srs-card-head-left">
        <h2 class="headword">${{esc(item.w)}}</h2>
        <div class="meta-line">
          ${{item.ipa ? `<span class="ipa">${{esc(item.ipa)}}</span>` : ""}}
          ${{item.ipa && item.pos ? `<span class="meta-sep" aria-hidden="true">·</span>` : ""}}
          ${{item.pos ? `<span class="pos">${{esc(item.pos)}}</span>` : ""}}
        </div>
      </div>
      <button type="button" class="speak" id="srsSpeakBtn">${{ICO_SPEAK}}<span>Dinle</span></button>
    </div>

    ${{srsRevealed ? `
      <div class="srs-answer">
        <p class="srs-primary-meaning">${{esc(primaryMeaning)}}</p>
        ${{extraHtml}}
        ${{phrasesHtml}}
        ${{exHtml}}
      </div>
      ${{gradeButtonsHtml}}
    ` : `
      <div class="srs-prompt-area">
        <p class="srs-prompt-hint">Anlamını hatırlamaya çalış, sonra kartı çevir.</p>
        <button type="button" class="btn-primary" data-srs-action="reveal">Anlamı Göster (Space)</button>
      </div>
    `}}
  `;

  srsMobileBarEl.innerHTML = srsRevealed
    ? gradeButtonsHtml
    : `<button type="button" class="btn-primary" data-srs-action="reveal">Anlamı Göster</button>`;

  wireSrsActions();
}}

document.querySelectorAll("#srsSizes [data-srs-n]").forEach(btn => {{
  btn.onclick = () => startReview(Number(btn.dataset.srsN));
}});
srsExitBtn.onclick = exitReview;
reviewBtn.onclick = () => reviewMode ? exitReview() : startReview(srsSize);

/* ==================== DICTIONARY VIEW ==================== */
function showDetail(idx, fromClick = false) {{
  if (reviewMode) {{
    reviewMode = false;
    document.body.classList.remove("mode-srs");
  }}
  if (chunksMode) {{
    chunksMode = false;
    if (chunksBtn) chunksBtn.classList.remove("active");
  }}
  selectedIdx = idx;
  const item = filtered[idx];
  if (!item) {{
    detailEl.innerHTML = `<p style="color:var(--outline);font-size:16px;">Sonuç bulunamadı.</p>`;
    return;
  }}

  listEl.querySelectorAll(".w-item.active").forEach(x => x.classList.remove("active"));
  const activeNode = listEl.querySelector(`.w-item[data-i="${{idx}}"]`);
  if (activeNode) {{
    activeNode.classList.add("active");
    activeNode.scrollIntoView({{ block: "nearest" }});
  }}
  if (fromClick && window.innerWidth <= 780) {{
    setMobileDrawer(false);
  }}

  const meaningsHtml = item.m.map(x => `<li>${{esc(x)}}</li>`).join("");
  const meaningsCls = item.m.length > 1 ? "meanings multi" : "meanings";
  const phrasesHtml = item.p.length
    ? `<section class="section"><h2 class="sec-title">Kalıplar</h2><ul class="phrases">${{item.p.map(x => `<li>${{formatPhrase(x)}}</li>`).join("")}}</ul></section>`
    : "";
  let exHtml = "";
  if (item.ex.length) {{
    const lines = item.ex.map(l =>
      l.startsWith("(") ? `<span class="tr">${{esc(l.replace(/^\\(|\\)$/g, ""))}}</span>` : `<div class="en">${{esc(l)}}</div>`
    ).join("");
    exHtml = `<section class="section"><h2 class="sec-title">Örnek</h2><blockquote class="example">${{lines}}</blockquote></section>`;
  }}

  detailEl.innerHTML = `
    <header class="word-header">
      <h1 class="headword">${{esc(item.w)}}</h1>
      <div class="meta-line">
        ${{item.ipa ? `<span class="ipa">${{esc(item.ipa)}}</span>` : ""}}
        ${{item.ipa && item.pos ? `<span class="meta-sep" aria-hidden="true">·</span>` : ""}}
        ${{item.pos ? `<span class="pos">${{esc(item.pos)}}</span>` : ""}}
        <button type="button" class="speak" id="speakBtn">${{ICO_SPEAK}}<span>Dinle</span></button>
      </div>
    </header>
    <section class="section">
      <h2 class="sec-title">Anlam</h2>
      <ul class="${{meaningsCls}}">${{meaningsHtml}}</ul>
    </section>
    ${{phrasesHtml}}
    ${{exHtml}}
  `;
  document.getElementById("speakBtn").onclick = () => speak(item.w);
  prefetchAudio(item.w);
}}

let lastLetter = "";
function renderMore() {{
  const oldMore = document.getElementById("moreBtn");
  if (oldMore) oldMore.remove();

  const frag = document.createDocumentFragment();
  const end = Math.min(shown + PAGE, filtered.length);
  for (let i = shown; i < end; i++) {{
    const item = filtered[i];
    const lt = (item.w[0] || "#").toUpperCase();
    if (!searchEl.value.trim() && lt !== lastLetter) {{
      lastLetter = lt;
      const sep = document.createElement("div");
      sep.className = "letter-sep";
      sep.textContent = lt;
      frag.appendChild(sep);
    }}
    const row = document.createElement("div");
    row.className = "w-item" + (i === selectedIdx ? " active" : "");
    row.dataset.i = i;
    row.innerHTML = `<div class="w-item-head"><span class="w-item-title">${{esc(item.w)}}</span><span class="w-item-dot" aria-hidden="true"></span></div><div class="w-item-sub">${{esc(item.m[0] || "")}}</div>`;
    row.onclick = () => showDetail(i, true);
    frag.appendChild(row);
  }}
  shown = end;
  if (shown < filtered.length) {{
    const btn = document.createElement("button");
    btn.id = "moreBtn";
    btn.className = "more-btn";
    btn.textContent = `Daha fazla (${{shown}} / ${{filtered.length}})`;
    btn.onclick = renderMore;
    frag.appendChild(btn);
  }}
  listEl.appendChild(frag);
}}

function applyFilter() {{
  const rawQ = searchEl.value.trim();
  const q = norm(rawQ);
  filtered = q ? DATA.filter(x => x.blob.includes(q)) : DATA;
  if (q) {{
    filtered = [...filtered].sort((a, b) => {{
      const r = x => x.wNorm === q ? 0 : x.wNorm.startsWith(q) ? 1 : x.wNorm.includes(q) ? 2 : 3;
      return r(a) - r(b) || a.wNorm.localeCompare(b.wNorm);
    }});
    if (window.innerWidth <= 780) setMobileDrawer(true);
  }}
  statsEl.textContent = filtered.length === DATA.length ? `${{DATA.length}} kelime` : `${{filtered.length}} / ${{DATA.length}}`;
  listEl.innerHTML = "";
  shown = 0;
  lastLetter = "";
  selectedIdx = 0;
  renderMore();
  showDetail(0);
}}

let t;
searchEl.addEventListener("input", () => {{ clearTimeout(t); t = setTimeout(applyFilter, 50); }});

document.addEventListener("keydown", e => {{
  const inInput = document.activeElement && (document.activeElement.tagName === "INPUT" || document.activeElement.tagName === "TEXTAREA");
  if (reviewMode) {{
    if (e.key === "Escape") {{ e.preventDefault(); exitReview(); return; }}
    if (e.key === " " && !srsRevealed && srsQueue.length) {{ e.preventDefault(); srsRevealed = true; renderReview(); return; }}
    if (srsRevealed && e.key === "1") {{ e.preventDefault(); gradeCard(false); return; }}
    if (srsRevealed && e.key === "2") {{ e.preventDefault(); gradeCard(true); return; }}
    return;
  }}
  if (e.key === "/" && !inInput) {{
    e.preventDefault(); searchEl.focus(); searchEl.select();
  }} else if (e.key === "Escape" && document.activeElement === searchEl) {{
    searchEl.value = ""; applyFilter();
  }} else if (e.key === "ArrowDown" && !inInput && filtered.length) {{
    e.preventDefault();
    const nxt = Math.min(selectedIdx + 1, filtered.length - 1);
    if (nxt >= shown) renderMore();
    showDetail(nxt);
  }} else if (e.key === "ArrowUp" && !inInput && filtered.length) {{
    e.preventDefault();
    showDetail(Math.max(selectedIdx - 1, 0));
  }}
}});

applyFilter();
</script>
</body>
</html>
"""


def main():
    parser = argparse.ArgumentParser(description="Normalize vocabulary.md and build offline vocab HTML")
    parser.add_argument("--import-inbox", action="store_true", help="Import & merge notes/00-inbox.md into vocabulary.md")
    parser.add_argument("--normalize", action="store_true", help="Deduplicate & alphabetically sort vocabulary.md")
    parser.add_argument("--input", type=Path, default=None, help="Override input vocabulary.md path")
    parser.add_argument("--output", type=Path, default=None, help="Override output HTML path")
    args = parser.parse_args()

    vocab_md = args.input or VOCAB_MD
    vocab_html = args.output or VOCAB_HTML

    entries = []
    if vocab_md.exists():
        entries.extend(parse_markdown(vocab_md.read_text(encoding="utf-8")))

    inbox_count = 0
    if args.import_inbox and INBOX_MD.exists():
        inbox_entries = parse_markdown(INBOX_MD.read_text(encoding="utf-8"))
        inbox_count = len(inbox_entries)
        entries.extend(inbox_entries)

    if args.import_inbox or args.normalize or not vocab_md.exists():
        merged, dups_removed = dedupe_and_merge(entries)
        vocab_md.parent.mkdir(parents=True, exist_ok=True)
        vocab_md.write_text(render_markdown(merged), encoding="utf-8")
        print(f"Wrote {vocab_md}: {len(merged)} unique words (imported {inbox_count} from inbox, removed {dups_removed} duplicates)")
        entries = merged
    else:
        print(f"Loaded {vocab_md}: {len(entries)} words")

    chunks = []
    if TRACKER_MD.exists():
        chunks = parse_chunks_from_tracker(TRACKER_MD.read_text(encoding="utf-8"))

    vocab_html.parent.mkdir(parents=True, exist_ok=True)
    vocab_html.write_text(build_html(entries, chunks=chunks), encoding="utf-8")
    size_kb = vocab_html.stat().st_size / 1024
    print(f"Wrote {vocab_html}: {len(entries)} words, {len(chunks)} active chunks ({size_kb:.1f} KB)")


if __name__ == "__main__":
    main()
