#!/usr/bin/env python3
"""Turn numbered PDF, video, and external-link pages into a simple website.

START HERE
==========
You do not need to edit the Python code for normal use. Add PDFs and optional
media link files to the folders shown below, then run the script or choose
Publish in the connected GitHub Actions workflow.

FOLDER EXAMPLE
==============
games/
  museum-mystery/                 # one folder per game
    title.txt                     # optional: friendly game title
    description.txt               # optional: short welcome message
    cover.png                     # optional: shared banner image for this game's pages
    styles.txt                    # optional: colours/font for this game's site frame
    page_titles.csv               # optional: menu and banner title overrides
    pdfs/                          # optional: PDF pages for this game
      010_Welcome.pdf
      020_Interview.pdf
      030_Final_Clue.pdf
    media/                         # optional: videos, link pages, or slideshows
      005_Case_Introduction.mp4    # standalone video page
      006_Interview.txt             # standalone YouTube/audio page (no PDF needed)
      020_Interview.mp4            # local video shown on the matching PDF page
      030_Final_Clue.pptx           # one slideshow file, converted by the workflow
    locks/                         # optional: answers for game-play locks
      030_Final_Clue.txt
    surveys/                       # optional: feedback on team station pages
      020_Interview.txt

NUMBERING
=========
Each PDF, standalone video, or standalone link-page name starts with a
three-digit number, then _ or -, then a name. Lower numbers appear first. Leave gaps so new pages can be
added later without renaming the other files. A multi-page PDF is one website
page, with all of its PDF pages shown in order. A numbered video with no
matching PDF creates its own page. A video whose filename stem exactly matches
a PDF is shown before that PDF on the same page.

VIDEO, AUDIO, AND SLIDESHOWS
=====================
To show a local video, upload an .mp4 or .webm into media/ with the same
filename stem as its PDF. For example, 020_Interview.mp4 goes with
pdfs/020_Interview.pdf. The centered video player includes browser playback
and full-screen controls.

To make a video its own page, upload a numbered .mp4 or .webm into media/ that
does not have a PDF with the same filename stem. A numbered media .txt file
with a YouTube or audio link can also create its own page without a PDF. For
example, media/005_Case_Introduction.txt creates a link-only page before
pdfs/010_Home.pdf.

To show a click-through slideshow, upload one .pdf, .pptx, .ppsx, or .odp file
into media/ with the same filename stem as its matching PDF. For example,
media/030_Final_Clue.pptx goes with pdfs/030_Final_Clue.pdf. The workflow
converts PowerPoint and OpenDocument files to PDF, then builds a centered
slideshow with Previous, Next, a slide count, and a Full screen button. Slides
appear before the matching page's PDF. You do not need to make or upload
separate slide images.

Keynote .key files must first be exported as PDF or PowerPoint. MP4 videos
remain videos rather than click-through slideshows.

For externally hosted videos or audio links, make a .txt file in media. To add
the link to a PDF page, use the same filename stem as the PDF, such as
020_Interview.txt. To create a link-only page, use its own numbered name, such
as 005_Case_Introduction.txt; no PDF is needed. Put one or both lines in it:

    youtube=https://youtu.be/VIDEO_ID
    audio=https://example.org/audio/interview.mp3

YouTube stays hosted on YouTube. Direct audio links get an audio player; other
audio links appear as clickable links. Large local videos (up to the GitHub
repository's file limits) can be uploaded into the media folder.

OPTIONAL STATION SURVEYS
========================
Add a surveys/*.txt file with the same filename stem as the station's PDF,
video, or link page. Use question= for required emoji feedback, suggestion=
for written feedback, or both. For a required text-only response, use just:

    suggestion=What is your S.M.A.R.T. Goal for the next month?

With both fields, emoji feedback is required and written feedback is optional.
Custom options= (emoji|label pairs separated by semicolons) require question=.

OPTIONAL PAGE TITLE OVERRIDES
=============================
Add page_titles.csv beside title.txt to give a page a custom menu title and/or
banner title. The three-digit page number connects each row to a PDF page or
standalone video page. Blank title cells keep the title derived from its filename.

    page_number,menu_title,banner_title
    010,Executive Lunchroom - Activity,Executive Lunchroom

Edit this CSV in the GitHub website, then run Publish again to update the site.

OPTIONAL GAME COVER IMAGE
=========================
Place one image named cover.png, cover.jpg, cover.jpeg, or cover.webp beside
title.txt in that game's folder. The same image becomes the banner on every
section page, with that section's title shown over the image.

RUN LOCALLY (OPTIONAL)
=====================
Install the PDF tool once:  python -m pip install pymupdf
Build the site:            python build_game_site.py --games-dir games --output-dir site

The generated website goes into the site folder. The GitHub Actions workflow
can run the same build and publish it for you.

OPTIONAL GAME STYLE SETTINGS
============================
The default website colours and font are set below in CSS. To customize the
menu, headings, buttons, and page frame for one game, add styles.txt to that
game's folder. Example:

    background=#eff3d2
    text=#071b63
    accent=#b00078
    font=Georgia, serif

Edit styles.txt, then build or publish again. The new style is applied to that
game. The PDF artwork itself stays exactly as designed because it is shown as
an image; styles.txt changes the website around it.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

try:
    import pymupdf
except ImportError as exc:
    raise SystemExit(
        "Missing dependency. Install it with: python -m pip install pymupdf"
    ) from exc

# These are the filename types the builder understands.
ORDER_RE = re.compile(r"^(\d{3})[_-](.+)\.pdf$", re.IGNORECASE)
NUMBERED_VIDEO_RE = re.compile(r"^(\d{3})[_-](.+)$", re.IGNORECASE)
AUDIO_EXTENSIONS = {".mp3", ".m4a", ".ogg", ".wav"}
VIDEO_EXTENSIONS = {".mp4", ".webm"}
SLIDE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
PRESENTATION_EXTENSIONS = {".pdf", ".pptx", ".ppsx", ".odp"}
COVER_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
STYLE_COLOR_KEYS = {"background", "text", "muted", "accent", "card", "border"}
STYLE_KEYS = STYLE_COLOR_KEYS | {"font"}
SAFE_FONT_RE = re.compile(r'^[A-Za-z0-9 ,"\'-]+$')
MARKER = ".mystery-site-generated"

# Style rules written into the generated website.
CSS = r"""
:root { color-scheme: light; --ink:#071b63; --muted:#344575; --teal:#0735c9;
        --paper:#eff3d2; --card:#ffffff; --line:#071b63; --coral:#b00078;
        --site-font:system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif; }
* { box-sizing:border-box; }
body { margin:0; background:var(--paper); color:var(--ink);
       font:16px/1.55 var(--site-font); }
header, main, footer { width:min(960px, calc(100% - 32px)); margin-inline:auto; }
header { padding:28px 0 16px; }
main { padding:8px 0 40px; }
footer { color:var(--muted); font-size:.9rem; padding:12px 0 28px; }
a { color:var(--teal); }
h1 { line-height:1.2; margin:.2rem 0 .5rem; font-size:clamp(1.8rem,4vw,2.6rem); }
h2 { font-size:1.15rem; }
.lede { color:var(--muted); margin:0; }
.crumbs { color:var(--muted); font-size:.95rem; }
.crumbs a { text-decoration:none; }
.page-list { list-style:none; padding:0; display:grid; gap:12px; }
.page-list a { display:block; padding:16px 18px; border:1px solid var(--line);
               border-radius:14px; background:var(--card); text-decoration:none; font-weight:650; }
.page-list a:hover, .page-list a:focus { outline:3px solid #b9e1df; }
.game-hero { position:relative; display:flex; flex-direction:column; justify-content:center;
             width:100%; height:clamp(240px, 35vw, 460px); margin:0 auto 24px; padding:0 16px;
             background:linear-gradient(135deg,#f1f5d8,#dfe9b4); }
.hero-art, .hero-shade { position:absolute; inset:0; width:100%; height:100%; }
.hero-art { object-fit:cover; }
.hero-shade { background:#071b6318; }
.hero-content { position:relative; z-index:2; width:min(960px, 100%); margin:auto;
                padding:24px 0; text-align:center; }
.hero-content h1 { display:inline-block; margin:0; padding:12px 22px; border-radius:22px;
                   color:var(--ink); background:#ffffffb8; font-size:clamp(2rem,6vw,4.5rem);
                   text-wrap:balance; }
.hero-content .lede { margin-top:12px; color:var(--ink); font-size:1.1rem; }
.hero-toolbar { position:absolute; z-index:3; inset:auto 0 0; width:100%; margin:0; padding:12px max(16px, calc((100% - 960px)/2)); }
.hero-toolbar .header-row { justify-content:flex-end; }
.hero-toolbar .crumbs { display:none; }
.pdf-page { display:block; width:100%; height:auto; margin:0 auto 18px;
            border:1px solid var(--line); background:white; box-shadow:0 4px 16px #172b3b14; }
.media-block { background:var(--card); border:1px solid var(--line); border-radius:14px;
               padding:16px; margin:16px auto; text-align:center; }
.media-block > strong { display:block; }
audio, video { display:block; width:100%; max-width:760px; margin:8px auto 0; }
.video-frame { position:relative; width:100%; max-width:900px; aspect-ratio:16/9; margin:8px auto 0; }
.video-frame iframe { position:absolute; inset:0; width:100%; height:100%; border:0; }
.controls { display:flex; gap:16px; justify-content:space-between; align-items:center; margin:20px 0; }
.button { display:inline-block; border-radius:999px; padding:10px 16px; background:var(--coral);
          color:white; text-decoration:none; font-weight:650; }
button.button { font-family:inherit; font-size:inherit; line-height:inherit; border:0; cursor:pointer; }
button.button:disabled { cursor:default; }
.done-box { margin:24px 0; padding:clamp(16px,3vw,28px); border:1px solid var(--line);
            border-radius:16px; background:var(--card); }
.feedback-box h2 { margin:0 0 .75rem; font-size:1.4rem; }
.feedback-box fieldset { min-inline-size:0; border:0; margin:0 0 1rem; padding:0; }
.feedback-box legend { padding:0; margin-bottom:.75rem; font-size:1.125rem; font-weight:750; }
.feedback-options { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,9rem),1fr)); gap:12px; }
.feedback-option { display:flex; flex-wrap:wrap; align-items:center; gap:.5rem; min-height:68px;
                   padding:.75rem; border:1px solid var(--line); border-radius:12px; cursor:pointer;
                   font-weight:650; overflow-wrap:anywhere; }
.feedback-option input { width:1.2rem; height:1.2rem; margin:0; accent-color:var(--coral); }
.feedback-option span[aria-hidden="true"] { font-size:2rem; line-height:1; }
.feedback-option:has(input:checked) { border-color:var(--coral); box-shadow:inset 0 0 0 2px var(--coral); }
.feedback-option:focus-within, #doneButton:focus-visible { outline:3px solid var(--ink); outline-offset:3px; }
button#doneButton { min-height:56px; min-width:min(100%,10rem); padding:.65rem 1.5rem;
                    font-size:1.25rem; font-weight:750; }
@media (max-width:480px) {
  button#doneButton { width:100%; }
}
#doneStatus { margin:.75rem 0 0; font-size:clamp(1.125rem, 3vw, 1.5rem); font-weight:650; }
#doneStatus:empty { margin:0; }
.feedback-suggestion { display:block; margin-top:1rem; font-weight:650; }
textarea.feedback-suggestion { width:100%; margin:.4rem 0 1rem; padding:.65rem; border:1px solid var(--line);
                               border-radius:8px; background:var(--card); color:var(--ink); font:inherit; }
.written-feedback { margin:.4rem 0 0; white-space:pre-wrap; overflow-wrap:anywhere; }
.button.secondary { background:white; color:var(--teal); border:1px solid var(--teal); }
.page-header { position:relative; }
.header-row { display:flex; align-items:center; justify-content:space-between; gap:16px; }
.header-row .crumbs { margin:0; }
.menu-toggle { display:inline-flex; align-items:center; gap:10px; padding:11px 16px;
               border:0; border-radius:18px; color:white;
               background:var(--coral); font:inherit; font-weight:750; cursor:pointer; box-shadow:0 5px 18px #071b6325; }
.menu-toggle:hover, .menu-toggle:focus-visible { outline:3px solid #b9e1df; }
.hamburger { display:grid; gap:4px; width:20px; }
.hamburger span { display:block; height:2px; border-radius:2px; background:currentColor; }
.page-menu { position:fixed; z-index:20; top:12px; right:16px; width:min(360px, calc(100vw - 32px));
             max-height:calc(100vh - 24px); max-height:calc(100dvh - 24px);
             overflow-y:auto; overscroll-behavior:contain; -webkit-overflow-scrolling:touch; padding:12px;
             border:1px solid var(--line); border-radius:14px; background:var(--card);
             box-shadow:0 12px 32px #172b3b24; }
.page-menu ol { list-style:none; margin:0; padding:0; display:grid; gap:4px; }
.page-menu a { display:block; padding:10px 12px; border-radius:8px; text-decoration:none; }
.page-menu a:hover, .page-menu a:focus-visible { outline:2px solid #b9e1df; }
.page-menu a[aria-current="page"] { color:var(--ink); background:#e6f4f2; font-weight:700; }
.slideshow { width:min(900px, 100%); margin:16px auto; padding:16px; text-align:center;
             border:1px solid var(--line); border-radius:14px; background:var(--card); }
.slide-stage { min-height:180px; display:grid; place-items:center; }
.slide-image { display:block; max-width:100%; max-height:72vh; width:auto; height:auto; object-fit:contain; }
.slide-controls { display:flex; align-items:center; justify-content:center; gap:16px; margin-top:12px; }
.slide-controls button, .slide-fullscreen { border:0; border-radius:999px; padding:9px 16px; color:white;
                 background:var(--coral); font:inherit; font-weight:700; cursor:pointer; }
.slide-count { min-width:4.5em; color:var(--ink); font-weight:700; }
.slide-fullscreen { margin-top:10px; }
.slideshow:fullscreen { width:100vw; height:100vh; margin:0; border:0; border-radius:0;
                        display:flex; flex-direction:column; justify-content:center; background:#071b63; color:white; }
.slideshow:fullscreen .slide-stage { flex:1; min-height:0; }
.slideshow:fullscreen .slide-image { max-height:calc(100vh - 150px); }
.slideshow:fullscreen .slide-count { color:white; }
.lock-box { max-width:520px; padding:22px; background:#e6f4f2; border-radius:16px; }
.lock-box label { display:block; font-weight:650; margin-bottom:8px; }
.lock-box input { width:100%; padding:12px; border:1px solid #8bb8b7; border-radius:8px; font:inherit; }
.lock-box button { margin-top:12px; padding:11px 16px; border:0; border-radius:8px;
                    color:white; background:var(--coral); font:inherit; font-weight:650; cursor:pointer; }
.lock-error { color:#b63c28; min-height:1.5em; margin:.6rem 0 0; }
[hidden] { display:none !important; }
@media (max-width:600px) {
  header { padding-top:12px; }
  .game-hero { height:clamp(235px, 58vw, 340px); margin-bottom:16px; }
  .hero-content { padding:12px 8px 68px; }
  .hero-content h1 { padding:10px 13px; border-radius:16px; font-size:clamp(1.7rem, 8vw, 2.5rem); }
  .hero-toolbar { padding:10px 14px; }
  .menu-toggle { padding:9px 12px; gap:8px; font-size:.92rem; }
  .hamburger { width:18px; }
  .page-menu { right:12px; width:min(340px, calc(100vw - 24px)); }
  .controls { flex-direction:row; gap:12px; }
  .controls > * { min-width:0; }
  .controls .button { padding:8px 13px; font-size:.95rem; }
  .slide-controls { gap:8px; }
  .slide-controls button, .slide-fullscreen { padding:8px 12px; font-size:.95rem; }
}
"""

# Small browser script for the optional game-answer puzzle lock.
UNLOCK_JS = r"""
document.querySelectorAll('[data-game-lock]').forEach((form) => {
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const entered = form.querySelector('input').value.trim().normalize('NFC').toLocaleLowerCase();
    const expected = form.dataset.answer.trim().normalize('NFC').toLocaleLowerCase();
    const content = document.getElementById(form.dataset.content);
    const error = form.querySelector('.lock-error');
    if (entered === expected) {
      content.hidden = false;
      form.hidden = true;
    } else {
      error.textContent = 'That answer did not unlock the page. Please try again.';
    }
  });
});
"""

# Small browser script for the collapsible list of pages in a game.
MENU_JS = r"""
document.querySelectorAll('[data-menu-toggle]').forEach((button) => {
  const menu = document.getElementById(button.getAttribute('aria-controls'));
  if (!menu) return;

  const setOpen = (open) => {
    menu.hidden = !open;
    button.setAttribute('aria-expanded', String(open));
    button.setAttribute('aria-label', open ? 'Close page menu' : 'Open page menu');
    if (open) positionMenu();
  };

  const positionMenu = () => {
    const buttonRect = button.getBoundingClientRect();
    const viewportHeight = window.visualViewport ? window.visualViewport.height : window.innerHeight;
    const availableHeight = Math.max(120, viewportHeight - 24);
    menu.style.maxHeight = `${availableHeight}px`;
    menu.style.right = `${Math.max(12, window.innerWidth - buttonRect.right)}px`;
    const menuHeight = Math.min(menu.scrollHeight, availableHeight);
    const top = Math.max(12, Math.min(buttonRect.top - 12 - menuHeight, viewportHeight - menuHeight - 12));
    menu.style.top = `${top}px`;
  };

  button.addEventListener('click', () => {
    setOpen(button.getAttribute('aria-expanded') !== 'true');
  });
  window.addEventListener('resize', () => {
    if (!menu.hidden) positionMenu();
  });
  if (window.visualViewport) {
    window.visualViewport.addEventListener('resize', () => {
      if (!menu.hidden) positionMenu();
    });
  }
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !menu.hidden) {
      setOpen(false);
      button.focus();
    }
  });
  document.addEventListener('click', (event) => {
    if (!menu.hidden && !menu.contains(event.target) && !button.contains(event.target)) {
      setOpen(false);
    }
  });
});
"""

SLIDESHOW_JS = r"""
document.querySelectorAll('[data-slideshow]').forEach((show) => {
  const slides = [...show.querySelectorAll('[data-slide]')];
  const counter = show.querySelector('[data-slide-count]');
  const previous = show.querySelector('[data-slide-prev]');
  const next = show.querySelector('[data-slide-next]');
  const full = show.querySelector('[data-slide-fullscreen]');
  let current = 0;
  const display = () => {
    slides.forEach((slide, index) => { slide.hidden = index !== current; });
    counter.textContent = `${current + 1} / ${slides.length}`;
    previous.disabled = current === 0;
    next.disabled = current === slides.length - 1;
  };
  previous.addEventListener('click', () => { if (current > 0) current--; display(); });
  next.addEventListener('click', () => { if (current < slides.length - 1) current++; display(); });
  full.addEventListener('click', async () => {
    try {
      if (!document.fullscreenElement) await show.requestFullscreen();
      else await document.exitFullscreen();
    } catch (_) { window.open(slides[current].src, '_blank', 'noopener'); }
  });
  document.addEventListener('fullscreenchange', () => {
    full.textContent = document.fullscreenElement === show ? 'Exit full screen' : 'Full screen';
  });
  display();
});
"""


def slugify(value: str) -> str:
    """Return a readable, URL-safe slug."""
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^A-Za-z0-9]+", "-", value).strip("-").lower()
    return value or "game"


def escape(value: object) -> str:
    return html.escape(str(value), quote=True)


def safe_read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path} must be saved as UTF-8 text") from exc


def read_game_styles(game_dir: Path) -> dict[str, str]:
    """Read optional, beginner-editable colours and font from styles.txt."""
    style_path = game_dir / "styles.txt"
    if not style_path.is_file():
        return {}

    styles: dict[str, str] = {}
    for line_number, raw_line in enumerate(style_path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("//"):
            continue
        if "=" not in line:
            raise ValueError(f"{style_path}, line {line_number}: use setting=value")
        key, value = (part.strip() for part in line.split("=", 1))
        key = key.casefold()
        if key not in STYLE_KEYS:
            allowed = ", ".join(sorted(STYLE_KEYS))
            raise ValueError(f"{style_path}, line {line_number}: use one of these settings: {allowed}")
        if key in styles:
            raise ValueError(f"{style_path}, line {line_number}: {key} is listed more than once")
        if key in STYLE_COLOR_KEYS and not re.fullmatch(r"#[0-9A-Fa-f]{3}(?:[0-9A-Fa-f]{3})?", value):
            raise ValueError(f"{style_path}, line {line_number}: {key} must be a hex colour such as #203246")
        if key == "font" and (not value or not SAFE_FONT_RE.fullmatch(value)):
            raise ValueError(f"{style_path}, line {line_number}: enter a simple font list, such as Georgia, serif")
        styles[key] = value
    return styles


def render_game_theme(styles: dict[str, str]) -> str:
    """Make small CSS overrides; the normal CSS remains the default theme."""
    css_variables = {
        "background": "--paper",
        "text": "--ink",
        "muted": "--muted",
        "accent": "--coral",
        "card": "--card",
        "border": "--line",
        "font": "--site-font",
    }
    overrides = "\n".join(
        f"  {css_variables[key]}: {value};"
        for key, value in styles.items()
    )
    return f":root {{\n{overrides}\n}}\n" if overrides else ":root {}\n"


def find_matching_media(media_dir: Path, pdf_stem: str) -> list[Path]:
    """Find media files whose name before the extension matches the PDF."""
    if not media_dir.is_dir():
        return []
    matches = []
    for path in media_dir.iterdir():
        if path.is_file() and path.stem.casefold() == pdf_stem.casefold():
            if path.suffix.lower() in AUDIO_EXTENSIONS | VIDEO_EXTENSIONS:
                matches.append(path)
    return sorted(matches, key=lambda p: (p.suffix.lower() not in VIDEO_EXTENSIONS, p.name.casefold()))


def find_slideshow_images(media_dir: Path, pdf_stem: str) -> list[Path]:
    """Images inside media/<exact PDF stem>/ form an ordered slideshow."""
    if not media_dir.is_dir():
        return []
    slide_dir = next(
        (path for path in media_dir.iterdir() if path.is_dir() and path.name.casefold() == pdf_stem.casefold()),
        media_dir / pdf_stem,
    )
    if not slide_dir.is_dir():
        return []
    images = [p for p in slide_dir.iterdir() if p.is_file() and p.suffix.casefold() in SLIDE_EXTENSIONS]
    return sorted(images, key=lambda p: (p.name.casefold(), p.name))


def find_matching_presentation(media_dir: Path, pdf_stem: str) -> Path | None:
    """Find one uploaded slideshow file associated with a numbered PDF page."""
    if not media_dir.is_dir():
        return None
    matches = [
        path for path in media_dir.iterdir()
        if path.is_file()
        and path.stem.casefold() == pdf_stem.casefold()
        and path.suffix.casefold() in PRESENTATION_EXTENSIONS
    ]
    if len(matches) > 1:
        names = ", ".join(path.name for path in sorted(matches, key=lambda p: p.name.casefold()))
        raise ValueError(
            f"Use only one slideshow file for {pdf_stem}; found: {names}"
        )
    return matches[0] if matches else None


def render_uploaded_slideshow(source: Path, media_out_dir: Path, slug: str, dpi: int) -> list[str]:
    """Convert an uploaded deck to PDF if needed, then render it as slide images."""
    if source.suffix.casefold() == ".pdf":
        pdf_path = source
        return build_page_images(pdf_path, media_out_dir, f"{slug}-slide", dpi)

    soffice = shutil.which("soffice")
    if not soffice:
        raise ValueError(
            f"Cannot convert {source.name}: LibreOffice is not installed. "
            "The GitHub workflow must install libreoffice-impress for .pptx, .ppsx, and .odp slideshows."
        )

    with tempfile.TemporaryDirectory(prefix="game-slideshow-") as temporary_directory:
        conversion_dir = Path(temporary_directory)
        try:
            result = subprocess.run(
                [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(conversion_dir), str(source)],
                check=False,
                capture_output=True,
                text=True,
                timeout=180,
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError(f"Converting slideshow {source.name} took longer than 3 minutes") from exc
        pdf_path = conversion_dir / f"{source.stem}.pdf"
        if result.returncode != 0 or not pdf_path.is_file():
            detail = (result.stderr or result.stdout or "No conversion details were returned.").strip()
            raise ValueError(f"Could not convert slideshow {source.name}: {detail}")
        return build_page_images(pdf_path, media_out_dir, f"{slug}-slide", dpi)


def page_title_from_stem(stem: str) -> str:
    match = NUMBERED_VIDEO_RE.match(stem)
    raw = match.group(2) if match else stem
    return re.sub(r"[_-]+", " ", raw).strip().title()


def page_title(pdf_path: Path) -> str:
    return page_title_from_stem(pdf_path.stem)


def read_page_title_overrides(game_dir: Path, records: list[dict]) -> dict[int, dict[str, str]]:
    """Read optional per-page menu and banner titles from page_titles.csv."""
    csv_path = game_dir / "page_titles.csv"
    if not csv_path.is_file():
        return {}

    known_pages = {item["order"] for item in records}
    overrides: dict[int, dict[str, str]] = {}
    required_columns = {"page_number", "menu_title", "banner_title"}

    try:
        with csv_path.open("r", encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            if not reader.fieldnames:
                raise ValueError(f"{csv_path} is empty; add the page_titles.csv column headings")
            reader.fieldnames = [name.strip() if name else name for name in reader.fieldnames]
            missing = required_columns - set(reader.fieldnames)
            if missing:
                raise ValueError(
                    f"{csv_path} needs these column headings: "
                    "page_number,menu_title,banner_title"
                )

            for line_number, row in enumerate(reader, start=2):
                if not row or not any((value or "").strip() for value in row.values() if isinstance(value, str)):
                    continue
                number_text = (row.get("page_number") or "").strip()
                if not re.fullmatch(r"\d{3}", number_text):
                    raise ValueError(
                        f"{csv_path}, row {line_number}: page_number must be three digits, such as 010"
                    )
                order = int(number_text)
                if order not in known_pages:
                    raise ValueError(
                        f"{csv_path}, row {line_number}: no PDF or standalone video page "
                        f"with page number {number_text} was found"
                    )
                if order in overrides:
                    raise ValueError(
                        f"{csv_path}, row {line_number}: page number {number_text} is listed more than once"
                    )
                overrides[order] = {
                    "menu_title": (row.get("menu_title") or "").strip(),
                    "banner_title": (row.get("banner_title") or "").strip(),
                }
    except UnicodeDecodeError as exc:
        raise ValueError(f"{csv_path} must be saved as UTF-8 text") from exc

    return overrides


def read_page_links(path: Path) -> dict[str, str]:
    """Read optional video/audio URLs from a matching media/*.txt file."""
    values: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path} must be saved as UTF-8 text") from exc
    for line_number, line in enumerate(lines, start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ValueError(f"{path}, line {line_number}: use key=value, e.g. youtube=https://youtu.be/VIDEO_ID")
        key, value = (part.strip() for part in line.split("=", 1))
        key = key.casefold()
        if key not in {"youtube", "audio"}:
            raise ValueError(f"{path}, line {line_number}: supported keys are youtube and audio")
        if key in values:
            raise ValueError(f"{path}, line {line_number}: duplicate {key} entry")
        if not value.startswith("https://"):
            raise ValueError(f"{path}, line {line_number}: link must start with https://")
        values[key] = value
    return values


def youtube_embed_url(url: str, source: Path) -> str:
    """Convert a normal YouTube watch/share URL into an embed URL."""
    from urllib.parse import parse_qs, urlparse

    parsed = urlparse(url)
    host = (parsed.hostname or "").casefold()
    video_id = ""
    if host in {"youtu.be", "www.youtu.be"}:
        video_id = parsed.path.strip("/").split("/")[0]
    elif host in {"youtube.com", "www.youtube.com", "m.youtube.com", "youtube-nocookie.com", "www.youtube-nocookie.com"}:
        if parsed.path == "/watch":
            video_id = parse_qs(parsed.query).get("v", [""])[0]
        else:
            parts = parsed.path.strip("/").split("/")
            if len(parts) >= 2 and parts[0] in {"embed", "shorts", "live"}:
                video_id = parts[1]
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise ValueError(f"{source}: couldn't recognize this YouTube link: {url}")
    return f"https://www.youtube-nocookie.com/embed/{video_id}"


def find_matching_link_file(media_dir: Path, page_stem: str) -> Path | None:
    path = media_dir / f"{page_stem}.txt"
    return path if path.is_file() else None


def audio_is_direct_file(url: str) -> bool:
    from urllib.parse import urlparse

    return Path(urlparse(url).path).suffix.casefold() in AUDIO_EXTENSIONS


def find_pdf_records(game_dir: Path) -> list[dict]:
    pdf_dir = game_dir / "pdfs"
    if not pdf_dir.is_dir():
        return []

    records = []
    used_orders: dict[int, str] = {}
    for pdf_path in pdf_dir.iterdir():
        if not pdf_path.is_file() or pdf_path.suffix.lower() != ".pdf":
            continue
        match = ORDER_RE.match(pdf_path.name)
        if not match:
            raise ValueError(
                f"{pdf_path} must start with a three-digit order number and _ or -, "
                "for example 025_Extra_Clue.pdf"
            )
        order = int(match.group(1))
        if order in used_orders:
            raise ValueError(
                f"Duplicate order number {order:03d} in {pdf_dir}: "
                f"{used_orders[order]} and {pdf_path.name}"
            )
        used_orders[order] = pdf_path.name
        records.append({"order": order, "pdf": pdf_path, "source_stem": pdf_path.stem,
                        "slug": slugify(pdf_path.stem)})

    return sorted(records, key=lambda item: item["order"])


def find_page_records(game_dir: Path) -> list[dict]:
    """Combine PDFs with numbered video and link-only pages."""
    pdf_records = find_pdf_records(game_dir)
    media_dir = game_dir / "media"
    records = list(pdf_records)
    pdf_stems = {item["pdf"].stem.casefold() for item in pdf_records}
    video_stems: set[str] = set()
    used_orders = {item["order"]: item["pdf"].name for item in pdf_records}

    if media_dir.is_dir():
        for video_path in sorted(media_dir.iterdir(), key=lambda path: path.name.casefold()):
            if not video_path.is_file() or video_path.suffix.casefold() not in VIDEO_EXTENSIONS:
                continue
            # Matching videos are handled as media on their PDF page.
            if video_path.stem.casefold() in pdf_stems:
                continue

            match = NUMBERED_VIDEO_RE.fullmatch(video_path.stem)
            if not match:
                raise ValueError(
                    f"Standalone video {video_path} must start with a three-digit "
                    "page number and _ or -, for example 005_Case_Introduction.mp4"
                )
            order = int(match.group(1))
            if order in used_orders:
                raise ValueError(
                    f"Duplicate page number {order:03d} in {game_dir}: "
                    f"{used_orders[order]} and {video_path.name}"
                )
            used_orders[order] = video_path.name
            video_stems.add(video_path.stem.casefold())
            records.append({
                "order": order,
                "pdf": None,
                "video": video_path,
                "source_stem": video_path.stem,
                "slug": slugify(video_path.stem),
            })

        for link_path in sorted(media_dir.iterdir(), key=lambda path: path.name.casefold()):
            if not link_path.is_file() or link_path.suffix.casefold() != ".txt":
                continue
            # A matching text file adds video/audio to an existing PDF or
            # standalone video page. Otherwise a numbered link file is itself
            # a page, so a placeholder PDF is not required.
            if link_path.stem.casefold() in pdf_stems | video_stems:
                continue
            match = NUMBERED_VIDEO_RE.fullmatch(link_path.stem)
            if not match:
                continue
            links = read_page_links(link_path)
            if not links:
                raise ValueError(f"{link_path} must contain a youtube= or audio= link")
            order = int(match.group(1))
            if order in used_orders:
                raise ValueError(
                    f"Duplicate page number {order:03d} in {game_dir}: "
                    f"{used_orders[order]} and {link_path.name}"
                )
            used_orders[order] = link_path.name
            records.append({
                "order": order,
                "pdf": None,
                "video": None,
                "link": link_path,
                "source_stem": link_path.stem,
                "slug": slugify(link_path.stem),
            })

    return sorted(records, key=lambda item: item["order"])


DEFAULT_SURVEY_OPTIONS = [
    {"emoji": "😞", "label": "Not good"},
    {"emoji": "😐", "label": "Okay"},
    {"emoji": "🙂", "label": "Good"},
    {"emoji": "🤩", "label": "Excellent"},
]


def read_survey_file(path: Path) -> dict | None:
    """Read an optional emoji survey and written feedback prompt."""
    if not path.is_file():
        return None
    values = {}
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ValueError(f"{path}:{line_number}: use key=value, such as question=How was this station?")
        key, value = (part.strip() for part in line.split("=", 1))
        if key not in {"question", "options", "suggestion"}:
            raise ValueError(f"{path}:{line_number}: unknown setting {key!r}; use question=, options=, or suggestion=")
        if key in values:
            raise ValueError(f"{path}:{line_number}: {key}= may appear only once")
        values[key] = value
    question = values.get("question", "")
    suggestion = values.get("suggestion", "")
    if not question and not suggestion:
        raise ValueError(f"{path} must include a non-empty question= or suggestion= line")
    if not question and values.get("options"):
        raise ValueError(f"{path}: options= requires a non-empty question= line")
    options = DEFAULT_SURVEY_OPTIONS if question else []
    if values.get("options"):
        options = []
        for option in values["options"].split(";"):
            emoji, separator, label = option.partition("|")
            if not separator or not emoji.strip() or not label.strip():
                raise ValueError(
                    f"{path}: each option must be emoji|label, separated by semicolons; "
                    "for example 🙂|Good;🤩|Excellent"
                )
            options.append({"emoji": emoji.strip(), "label": label.strip()})
        if len(options) < 2 or len(options) > 7:
            raise ValueError(f"{path}: provide between 2 and 7 emoji options")
    return {"question": question, "options": options, "suggestion": suggestion}


def find_cover_image(game_dir: Path) -> Path | None:
    """Find the optional cover image beside a game's other settings files."""
    matches = sorted(
        (path for path in game_dir.iterdir()
         if path.is_file() and path.stem.casefold() == "cover"
         and path.suffix.casefold() in COVER_IMAGE_EXTENSIONS),
        key=lambda path: path.name.casefold(),
    )
    if len(matches) > 1:
        names = ", ".join(path.name for path in matches)
        raise ValueError(f"Use only one cover image in {game_dir}; found: {names}")
    return matches[0] if matches else None


def build_page_images(pdf_path: Path, image_dir: Path, stem_slug: str, dpi: int) -> list[str]:
    image_dir.mkdir(parents=True, exist_ok=True)
    images = []
    try:
        with pymupdf.open(pdf_path) as pdf:
            if pdf.page_count == 0:
                raise ValueError(f"PDF has no pages: {pdf_path}")
            for page_number, page in enumerate(pdf, start=1):
                image_name = f"{stem_slug}-{page_number:03d}.png"
                image_path = image_dir / image_name
                pixmap = page.get_pixmap(dpi=dpi, alpha=False)
                pixmap.save(image_path)
                images.append(image_name)
    except Exception as exc:
        raise ValueError(f"Could not render {pdf_path}: {exc}") from exc
    return images


def render_game_index(
    game_title: str,
    description: str,
    slug: str,
    records: list[dict],
    cover_name: str | None,
) -> str:
    first_page = f'{escape(records[0]["slug"])}.html'
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(game_title)}</title><meta http-equiv="refresh" content="0; url={first_page}">
<link rel="canonical" href="{first_page}"></head>
<body><p><a href="{first_page}">Open the first page</a></p></body></html>"""


def render_game_page(
    game_title: str,
    title: str,
    slug: str,
    image_names: list[str],
    media_names: list[str],
    slideshow_names: list[str],
    youtube_url: str,
    audio_url: str,
    password: str,
    previous: str | None,
    next_page: str | None,
    page_records: list[dict],
    cover_name: str | None,
    station: bool = False,
    game_slug: str = "",
    survey: dict | None = None,
    backend_url: str = "",
) -> str:
    image_html = "\n".join(
        f'<img class="pdf-page" src="images/{escape(name)}" '
        f'alt="Page {number} of {escape(title)}" loading="lazy">'
        for number, name in enumerate(image_names, start=1)
    )

    media_html_parts = []
    for name in media_names:
        ext = Path(name).suffix.lower()
        if ext in AUDIO_EXTENSIONS:
            media_html_parts.append(
                f'<section class="media-block"><strong>Listen</strong>'
                f'<audio controls preload="none" src="media/{escape(name)}">'
                'Your browser does not support audio playback.</audio></section>'
            )
        elif ext in VIDEO_EXTENSIONS:
            media_html_parts.append(
                f'<section class="media-block"><strong>Watch</strong>'
                f'<video controls playsinline preload="metadata" src="media/{escape(name)}">'
                'Your browser does not support video playback.</video></section>'
            )
    if slideshow_names:
        slides = "\n".join(
            f'<img class="slide-image" data-slide src="media/{escape(name)}" '
            f'alt="Slide {number} of {len(slideshow_names)} for {escape(title)}"'
            f'{"" if number == 1 else " hidden"}>'
            for number, name in enumerate(slideshow_names, start=1)
        )
        media_html_parts.append(
            '<section class="slideshow" data-slideshow aria-label="Picture slideshow">'
            f'<div class="slide-stage">{slides}</div>'
            '<div class="slide-controls">'
            '<button type="button" data-slide-prev aria-label="Previous image">← Previous</button>'
            '<span class="slide-count" data-slide-count aria-live="polite"></span>'
            '<button type="button" data-slide-next aria-label="Next image">Next →</button>'
            '</div><button class="slide-fullscreen" type="button" data-slide-fullscreen>Full screen</button>'
            '</section>'
        )
    media_html = "\n".join(media_html_parts)
    if youtube_url:
        media_html += (
            '\n<section class="media-block"><strong>Watch</strong>'
            f'<div class="video-frame"><iframe src="{escape(youtube_url)}" '
            f'title="Video for {escape(title)}" loading="lazy" '
            'allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" '
            'referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe></div></section>'
        )
    if audio_url:
        if audio_is_direct_file(audio_url):
            media_html += (
                '\n<section class="media-block"><strong>Listen</strong>'
                f'<audio controls preload="none" src="{escape(audio_url)}">'
                'Your browser does not support audio playback.</audio></section>'
            )
        else:
            media_html += (
                '\n<section class="media-block">'
                f'<a href="{escape(audio_url)}" target="_blank" rel="noopener">Open audio link</a></section>'
            )

    previous_link = (
        f'<a class="button secondary" href="{escape(previous)}.html">← Previous</a>'
        if previous else '<span></span>'
    )
    next_link = (
        f'<a class="button" href="{escape(next_page)}.html">Next →</a>'
        if next_page else '<span></span>'
    )

    menu_items = "\n".join(
        f'<li><a href="{escape(item["slug"])}.html"'
        + (' aria-current="page"' if item["slug"] == slug else "")
        + f'>{escape(item["menu_title"])}</a></li>'
        for item in page_records
    )
    cover_html = f'<img class="hero-art" src="{escape(cover_name)}" alt="">' if cover_name else ""

    survey_html = ""
    station_script = ""
    if station:
        if survey:
            rating_html = ""
            if survey.get("question"):
                options_html = "".join(
                    f'<label class="feedback-option"><input type="radio" name="feedback" '
                    f'value="{escape(option["emoji"])}" data-label="{escape(option["label"])}" required>'
                    f'<span aria-hidden="true">{escape(option["emoji"])}</span>'
                    f'<span>{escape(option["label"])}</span></label>'
                    for option in survey["options"]
                )
                rating_html = (
                    f'<fieldset><legend>{escape(survey["question"])}</legend>'
                    f'<div class="feedback-options">{options_html}</div></fieldset>'
                )
            suggestion_html = ""
            if survey.get("suggestion"):
                optional = " (Optional)" if survey.get("question") else ""
                required = "" if survey.get("question") else " required"
                suggestion_html = (
                    f'<label class="feedback-suggestion" for="feedbackSuggestion">'
                    f'{escape(survey["suggestion"])}{optional}</label>'
                    f'<textarea class="feedback-suggestion" id="feedbackSuggestion" rows="4"{required}></textarea>'
                )
            survey_html = (
                '<section class="feedback-box"><h2>Quick feedback</h2>'
                f'{rating_html}{suggestion_html}</section>'
            )
        survey_json = json.dumps(survey, ensure_ascii=False).replace("<", "\\u003c")
        backend_json = json.dumps(backend_url)
        game_json = json.dumps(game_slug)
        station_json = json.dumps(slug)
        station_script = f"""<script>
(() => {{
  const endpoint = {backend_json}, survey = {survey_json};
  const params = new URLSearchParams(location.search);
  const status = document.getElementById('doneStatus');
  const button = document.getElementById('doneButton');
  button.addEventListener('click', async () => {{
    const sessionId = params.get('session'), teamId = params.get('team'), token = params.get('key');
    if (!sessionId || !teamId || !token) {{ status.textContent = 'Open the station using the link from your game host.'; return; }}
    if (!endpoint) {{ status.textContent = 'The host has not connected the online progress service yet.'; return; }}
    const choice = document.querySelector('input[name="feedback"]:checked');
    const suggestionField = document.getElementById('feedbackSuggestion');
    const writtenAnswer = suggestionField?.value.trim() || '';
    if (survey?.question && !choice) {{ status.textContent = 'Please select a feedback emoji first.'; return; }}
    if (survey?.suggestion && !survey.question && !writtenAnswer) {{
      status.textContent = 'Please enter your written answer first.';
      suggestionField?.focus();
      return;
    }}
    const payload = {{action:'done', gameSlug:{game_json}, sessionId, teamId, token,
      stationId:{station_json}, stationTitle:{json.dumps(title, ensure_ascii=False)},
      question:survey ? (survey.question || survey.suggestion) : '', answer:choice ? choice.value : '',
      answerLabel:choice ? choice.dataset.label : '',
      suggestion:writtenAnswer}};
    button.disabled = true;
    status.textContent = 'Sending your update…';
    try {{
      await fetch(endpoint, {{method:'POST', mode:'no-cors', keepalive:true, headers:{{'Content-Type':'text/plain;charset=UTF-8'}}, body:JSON.stringify(payload)}});
      status.textContent = 'Great, the host will send you your next link shortly 😊';
    }} catch (_) {{
      button.disabled = false;
      status.textContent = 'Could not send the update. Please tell your host directly.';
    }}
  }});
}})();
</script>"""

    if station:
        station_header = (
            f'<header class="game-hero"><img class="hero-art" src="{escape(cover_name)}" alt="">'
            if cover_name else '<header class="game-hero">'
        )
        station_header += f'<div class="hero-shade"></div><div class="hero-content"><h1>{escape(title)}</h1></div></header>'
        navigation_html = ""
        asset_prefix = "../../../"
    else:
        station_header = (
            f'<header class="game-hero page-header">{cover_html}<div class="hero-shade"></div>'
            '<div class="hero-toolbar"><div class="header-row">'
            '<button class="menu-toggle" type="button" data-menu-toggle aria-expanded="false" aria-controls="page-menu" aria-label="Open page menu">'
            '<span class="hamburger" aria-hidden="true"><span></span><span></span><span></span></span><span>Explore the Case</span></button></div></div>'
            f'<nav id="page-menu" class="page-menu" aria-label="Game contents" hidden><ol>{menu_items}</ol></nav>'
            f'<div class="hero-content"><h1>{escape(title)}</h1></div></header>'
        )
        navigation_html = f'<nav class="controls" aria-label="Page navigation">{previous_link}{next_link}</nav>'
        asset_prefix = "../"

    lock_id = f"content-{slug}"
    if password:
        password_form = f"""<form class="lock-box" data-game-lock data-answer="{escape(password)}" data-content="{escape(lock_id)}">
<label for="answer">Enter the answer to open this page</label>
<input id="answer" type="text" autocomplete="off" required>
<button type="submit">Unlock page</button><p class="lock-error" role="status" aria-live="polite"></p>
</form>"""
        password_section = f'<section class="lock-prompt">{password_form}</section>'
        content_start = f'<main id="{escape(lock_id)}" hidden>'
    else:
        password_form = ""
        password_section = ""
        content_start = "<main>"

    done_html = (
        '<div class="done-box">'
        f'{survey_html}<button class="button" id="doneButton" type="button">Done</button>'
        '<p id="doneStatus" role="status" aria-live="polite"></p></div>'
        if station else ""
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)} — {escape(game_title)}</title><link rel="stylesheet" href="{asset_prefix}site.css"><link rel="stylesheet" href="theme.css">
<script src="{asset_prefix}unlock.js" defer></script>{'' if station else f'<script src="{asset_prefix}menu.js" defer></script>'}<script src="{asset_prefix}slideshow.js" defer></script></head>
<body>{station_header}
{password_section}{content_start}
{media_html}{image_html}{done_html}
{navigation_html}
 </main>{station_script}</body></html>"""


def prepare_output(output_dir: Path) -> None:
    if output_dir.exists():
        if not output_dir.is_dir():
            raise ValueError(f"Output path is not a directory: {output_dir}")
        marker = output_dir / MARKER
        if any(output_dir.iterdir()) and not marker.is_file():
            raise ValueError(
                f"Refusing to replace non-generated output folder: {output_dir}. "
                f"Choose an empty folder or one previously built by this script."
            )
        if marker.is_file():
            shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / MARKER).write_text("Generated by build_game_site.py\n", encoding="utf-8")
    (output_dir / "site.css").write_text(CSS, encoding="utf-8")
    (output_dir / "unlock.js").write_text(UNLOCK_JS, encoding="utf-8")
    (output_dir / "menu.js").write_text(MENU_JS, encoding="utf-8")
    (output_dir / "slideshow.js").write_text(SLIDESHOW_JS, encoding="utf-8")


def render_root_redirect(game_slug: str, first_page_slug: str) -> str:
    target = f"{escape(game_slug)}/{escape(first_page_slug)}.html"
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="0; url={target}"><link rel="canonical" href="{target}"><title>Opening game</title></head>
<body><p><a href="{target}">Open the first page</a></p></body></html>'''


HOST_CSS = r"""
* { box-sizing:border-box; }
body { margin:0; min-height:100vh; background:var(--paper,#eff3d2); color:var(--ink,#071b63); font:16px/1.55 var(--site-font,system-ui,-apple-system,"Segoe UI",sans-serif); }
main { width:min(1800px,94vw); margin:clamp(24px,4vw,64px) auto; }
h1 { line-height:1.15; font-size:clamp(2rem,3vw,3rem); }
h2 { font-size:clamp(1.25rem,2vw,1.8rem); }
.muted { color:var(--muted,#344575); }
.panel, .team-card, .game-card { background:var(--card,#fff); border:1px solid var(--line,#071b63); border-radius:16px; padding:clamp(16px,2vw,28px); margin:16px 0; }
label { font-weight:650; display:block; margin:8px 0; }
input, button, a { font:inherit; }
input[type=number] { width:min(240px,100%); padding:12px 14px; border:1px solid var(--line,#071b63); border-radius:10px; color:var(--ink,#071b63); background:var(--card,#fff); }
input[type=text] { width:min(460px,100%); padding:12px 14px; border:1px solid var(--line,#071b63); border-radius:10px; color:var(--ink,#071b63); background:var(--card,#fff); }
button, .button { display:inline-flex; align-items:center; justify-content:center; min-height:44px; padding:10px 16px; border:1px solid transparent; border-radius:999px; background:var(--accent,#b00078); color:#fff; text-decoration:none; font-weight:700; cursor:pointer; }
button.secondary, .button.secondary { color:var(--teal,#0735c9); background:var(--card,#fff); border-color:var(--teal,#0735c9); }
button.danger { background:#a40000; }
button:disabled { opacity:.55; cursor:not-allowed; }
a { color:var(--teal,#0735c9); }
.table-wrap { overflow-x:auto; }
table { width:100%; border-collapse:collapse; background:var(--card,#fff); }
th, td { text-align:left; padding:14px; border-bottom:1px solid var(--line,#d3d9e3); vertical-align:top; }
.completed { color:#a40000; text-decoration:line-through; text-decoration-color:#d00000; text-decoration-thickness:2px; margin-right:12px; }
.current { font-weight:700; margin-right:12px; }
.team-grid, .game-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,360px),1fr)); gap:16px; }
.team-card, .game-card { margin:0; min-width:0; }
.team-card h3, .game-card h2 { margin-top:0; }
.team-route { margin-top:6px; color:var(--muted,#344575); font-size:.9rem; font-weight:400; overflow-wrap:anywhere; }
.game-card { display:flex; flex-direction:column; gap:14px; }
.game-card img { width:100%; max-height:260px; object-fit:cover; border-radius:10px; }
.game-actions { display:flex; flex-wrap:wrap; gap:10px; margin-top:auto; }
.station-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr)); gap:12px; }
.station-choice { display:grid; grid-template-columns:3rem minmax(0,1fr); align-items:start; gap:12px; width:100%; min-width:0; min-height:64px; padding:14px; border:1px solid var(--line,#071b63); border-radius:12px; background:var(--card,#fff); color:var(--ink,#071b63); text-align:left; white-space:normal; overflow-wrap:anywhere; word-break:normal; }
.station-choice:hover, .station-choice:focus-visible { outline:3px solid #b9e1df; }
.station-choice.selected { border-color:var(--accent,#b00078); box-shadow:inset 0 0 0 2px var(--accent,#b00078); }
.station-number { display:grid; place-items:center; width:2.4rem; height:2.4rem; border-radius:50%; background:var(--accent,#b00078); color:white; font-weight:800; }
.station-choice:not(.selected) .station-number { background:#e5eaf2; color:var(--ink,#071b63); }
.station-name { min-width:0; overflow-wrap:anywhere; }
.share-menu { display:flex; flex-wrap:wrap; gap:8px; margin-top:10px; }
.empty { color:var(--muted,#52617d); }
.site-link { overflow-wrap:anywhere; }
@media (max-width:700px) {
  main { width:94vw; margin:20px auto 40px; }
  th, td { padding:10px; }
  .game-actions > *, .team-card button { width:100%; }
}
[hidden] { display:none !important; }
"""


def render_host_hub(games: list[dict]) -> str:
    cards = []
    for game in games:
        cover = (
            f'<img src="../{escape(game["slug"])}/{escape(game["cover"].name)}" alt="">'
            if game["cover"] else ""
        )
        cards.append(
            f'<article class="game-card">{cover}<h2>{escape(game["title"])}</h2>'
            f'<p class="muted">{len(game["pages"])} game stations</p>'
            '<div class="game-actions">'
            f'<a class="button secondary" href="../{escape(game["slug"])}/index.html" target="_blank" rel="noopener">Open full game site</a>'
            f'<a class="button" href="{escape(game["slug"])}/index.html">Open host dashboard</a>'
            '</div></article>'
        )
    theme = render_game_theme(games[0]["styles"]) if games else ":root {}"
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Mystery game sites</title>
<link rel="stylesheet" href="../site.css"><style>{theme}{HOST_CSS}</style></head>
<body><main><h1>Mystery game sites</h1>
<p class="muted">Open the complete self-run game or its host dashboard.</p>
<section class="game-grid">{"".join(cards)}</section></main></body></html>'''


def render_host_dashboard(game: dict, backend_url: str = "") -> str:
    manifest = [
        {"id": item["slug"], "title": item["menu_title"],
         "path": f'../../stations/{game["slug"]}/{item["slug"]}/'}
        for item in game["pages"]
    ]
    pages_json = json.dumps(manifest, ensure_ascii=False).replace("<", "\\u003c")
    game_json = json.dumps(game["slug"])
    script = r"""
const pages = PAGE_MANIFEST, storageKey = `mystery-host-v2:${GAME_SLUG}`, backendUrl = BACKEND_URL;
const list = document.getElementById('stationList'), selected = [];
const esc = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const makeId = () => crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + '-' + Math.random().toString(36).slice(2);
const sendBackend = payload => backendUrl && fetch(backendUrl, {method:'POST', mode:'no-cors', keepalive:true, headers:{'Content-Type':'text/plain;charset=UTF-8'}, body:JSON.stringify(payload)}).catch(() => {});
function drawChoices() {
  list.innerHTML = pages.map(page => {
    const order = selected.indexOf(page.id), active = order >= 0;
    return `<button class="station-choice${active ? ' selected' : ''}" type="button" data-station="${esc(page.id)}" aria-pressed="${active}">
      <span class="station-number">${active ? order + 1 : '＋'}</span><span class="station-name">${esc(page.title)}</span></button>`;
  }).join('');
  list.querySelectorAll('[data-station]').forEach(button => button.addEventListener('click', () => {
    const id = button.dataset.station, index = selected.indexOf(id);
    if (index >= 0) selected.splice(index, 1); else selected.push(id);
    drawChoices();
  }));
  document.getElementById('flowCount').textContent = `${selected.length} station${selected.length === 1 ? '' : 's'} in game flow`;
}
document.getElementById('start').addEventListener('click', () => {
  const teamName = document.getElementById('firstTeamName').value.trim();
  if (!teamName) { alert('Enter a name for the first team.'); return; }
  if (!selected.length) { alert('Choose at least one station and click the stations in the order you want teams to visit them.'); return; }
  const state = {sessionId:makeId(), hostToken:makeId(), teams:[{id:makeId(), token:makeId(), name:teamName, flow:[...selected], completed:[], current:null}]};
  localStorage.setItem(storageKey, JSON.stringify(state));
  sendBackend({action:'registerTeam', gameSlug:GAME_SLUG, sessionId:state.sessionId, hostToken:state.hostToken, teamId:state.teams[0].id, token:state.teams[0].token, teamName, flow:state.teams[0].flow});
  const dashboard = window.open('monitor.html?session=' + encodeURIComponent(state.sessionId), '_blank');
  if (dashboard) dashboard.opener = null;
  document.getElementById('newTabHelp').hidden = false;
});
const resume = document.getElementById('resume');
if (localStorage.getItem(storageKey)) resume.hidden = false;
drawChoices();
""".replace("PAGE_MANIFEST", pages_json).replace("GAME_SLUG", game_json).replace("BACKEND_URL", json.dumps(backend_url))
    theme = render_game_theme(game["styles"])
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{escape(game["title"])} — Set up teams</title>
<link rel="stylesheet" href="../../site.css"><style>{theme}{HOST_CSS}</style></head><body><main>
<h1>{escape(game["title"])}: game setup</h1><p class="muted">Name your first team, then click stations in that team's visit order. Click a selected station again to remove it.</p>
<section class="panel"><label for="firstTeamName">First team name</label><input id="firstTeamName" type="text" maxlength="60" placeholder="For example, Group 1" required>
<h2>Game flow</h2><p id="flowCount" class="muted">0 stations in game flow</p><div id="stationList" class="station-grid"></div>
<p><button id="start" type="button">Initiate game</button> <a class="button secondary" href="../../{escape(game["slug"])}/index.html" target="_blank" rel="noopener">Open full game site</a></p>
<p id="newTabHelp" class="muted" hidden>The monitoring dashboard opened in a new tab. <a href="monitor.html" target="_blank" rel="noopener">Open it again</a>.</p>
<p id="resume" hidden><a href="monitor.html" target="_blank" rel="noopener">Return to the current monitoring dashboard</a></p></section>
<script>{script}</script></main></body></html>'''


def render_host_team_setup(game: dict, backend_url: str = "") -> str:
    manifest = [
        {"id": item["slug"], "title": item["menu_title"]}
        for item in game["pages"]
    ]
    pages_json = json.dumps(manifest, ensure_ascii=False).replace("<", "\\u003c")
    game_json = json.dumps(game["slug"])
    script = r"""
const pages = PAGE_MANIFEST, storageKey = `mystery-host-v2:${GAME_SLUG}`, backendUrl = BACKEND_URL;
const list = document.getElementById('stationList'), selected = [];
const esc = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const makeId = () => crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + '-' + Math.random().toString(36).slice(2);
const sendBackend = payload => backendUrl && fetch(backendUrl, {method:'POST', mode:'no-cors', keepalive:true, headers:{'Content-Type':'text/plain;charset=UTF-8'}, body:JSON.stringify(payload)}).catch(() => {});
let state;
try { state = JSON.parse(localStorage.getItem(storageKey) || 'null'); } catch (_) { state = null; }
if (!state || !Array.isArray(state.teams)) location.replace('index.html');
function drawChoices() {
  list.innerHTML = pages.map(page => {
    const order = selected.indexOf(page.id), active = order >= 0;
    return `<button class="station-choice${active ? ' selected' : ''}" type="button" data-station="${esc(page.id)}" aria-pressed="${active}">
      <span class="station-number">${active ? order + 1 : '＋'}</span><span class="station-name">${esc(page.title)}</span></button>`;
  }).join('');
  list.querySelectorAll('[data-station]').forEach(button => button.addEventListener('click', () => {
    const id = button.dataset.station, index = selected.indexOf(id);
    if (index >= 0) selected.splice(index, 1); else selected.push(id);
    drawChoices();
  }));
  document.getElementById('flowCount').textContent = `${selected.length} station${selected.length === 1 ? '' : 's'} in this team's flow`;
}
document.getElementById('start').addEventListener('click', () => {
  const name = document.getElementById('teamName').value.trim();
  if (!name) { alert('Enter a name for this team.'); return; }
  if (state.teams.some(team => team.name.trim().toLocaleLowerCase() === name.toLocaleLowerCase())) {
    alert('A team with that name already exists. Enter a different name.'); return;
  }
  if (!selected.length) { alert('Select at least one station for this team.'); return; }
  const team = {id:makeId(), token:makeId(), name, flow:[...selected], completed:[], current:null};
  state.teams.push(team);
  sendBackend({action:'registerTeam', gameSlug:GAME_SLUG, sessionId:state.sessionId, hostToken:state.hostToken, teamId:team.id, token:team.token, teamName:name, flow:team.flow});
  localStorage.setItem(storageKey, JSON.stringify(state)); location.href = 'monitor.html';
});
document.getElementById('existingTeams').textContent = state && Array.isArray(state.teams) ? state.teams.map(team => team.name).join(', ') : '';
drawChoices();
""".replace("PAGE_MANIFEST", pages_json).replace("GAME_SLUG", game_json).replace("BACKEND_URL", json.dumps(backend_url))
    theme = render_game_theme(game["styles"])
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{escape(game["title"])} — Add a team</title>
<link rel="stylesheet" href="../../site.css"><style>{theme}{HOST_CSS}</style></head><body><main>
<h1>{escape(game["title"])}: add a team</h1><p class="muted">Enter a unique team name, then click stations in this team's visit order.</p>
<section class="panel"><label for="teamName">Team name</label><input id="teamName" type="text" maxlength="60" placeholder="Enter team name" required>
<p class="muted"><strong>Existing teams:</strong> <span id="existingTeams"></span></p>
<h2>This team's game flow</h2><p id="flowCount" class="muted">0 stations in this team's flow</p><div id="stationList" class="station-grid"></div>
<p><button id="start" type="button">Initiate team</button> <a class="button secondary" href="monitor.html">Cancel and return to tracking</a></p></section>
<script>{script}</script></main></body></html>'''


def render_host_monitor(game: dict, backend_url: str = "") -> str:
    manifest = [
        {"id": item["slug"], "title": item["menu_title"],
         "path": f'../../stations/{game["slug"]}/{item["slug"]}/'}
        for item in game["pages"]
    ]
    pages_json = json.dumps(manifest, ensure_ascii=False).replace("<", "\\u003c")
    game_json = json.dumps(game["slug"])
    script = r"""
const pages = PAGE_MANIFEST, storageKey = `mystery-host-v2:${GAME_SLUG}`;
const esc = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const siteUrl = page => new URL(page.path, location.href).href;
const saved = () => { try { return JSON.parse(localStorage.getItem(storageKey) || 'null'); } catch (_) { return null; } };
let state = saved();
const pageFor = id => pages.find(page => page.id === id);
const save = () => localStorage.setItem(storageKey, JSON.stringify(state));
function draw() {
  if (!state || !Array.isArray(state.teams)) { location.replace('index.html'); return; }
  const rows = state.teams.map((team, index) => {
    const teamFlow = team.flow || state.flow || [];
    const current = pageFor(team.current);
    const completed = (team.completed || []).map(pageFor).filter(Boolean).map(page => `<a class="completed site-link" href="${esc(siteUrl(page))}" target="_blank" rel="noopener">${esc(page.title)}</a>`).join('<br>') || '<span class="empty">None yet</span>';
    const nextIndex = team.completed.length + (current ? 1 : 0);
    const next = pageFor(teamFlow[nextIndex]);
    const route = teamFlow.map((id, routeIndex) => `${routeIndex + 1}. ${pageFor(id)?.title || id}`).join(' → ');
    const currentCell = current ? `<a class="current site-link" href="${esc(siteUrl(current))}" target="_blank" rel="noopener">${esc(current.title)}</a>` : '<span class="empty">Not assigned</span>';
    const nextCell = next ? esc(next.title) : '<span class="empty">Game complete</span>';
    const action = current
      ? `<button class="secondary" type="button" data-complete="${index}">Mark complete</button> <button type="button" data-share="${index}" aria-expanded="false">Share current link</button>
         <div class="share-menu" id="share-${index}" hidden>
         <button class="secondary" type="button" data-copy="${index}">Copy link</button></div>`
      : `<button type="button" data-assign="${index}" ${next ? '' : 'disabled'}>Assign next station</button>`;
    return `<tr><th scope="row">${esc(team.name)}<div class="team-route">${esc(route)}</div></th><td>${completed}</td><td>${currentCell}</td><td>${nextCell}</td><td>${action}</td><td><button class="danger" type="button" data-delete="${index}">Archive team</button></td></tr>`;
  }).join('');
  document.getElementById('teamRows').innerHTML = rows;
  document.querySelectorAll('[data-assign]').forEach(button => button.addEventListener('click', () => {
    const team = state.teams[Number(button.dataset.assign)], teamFlow = team.flow || state.flow || [], next = teamFlow[team.completed.length];
    if (next && !team.current) { team.current = next; save(); draw(); }
  }));
  document.querySelectorAll('[data-complete]').forEach(button => button.addEventListener('click', () => {
    const team = state.teams[Number(button.dataset.complete)];
    if (team.current) { team.completed.push(team.current); team.current = null; save(); draw(); }
  }));
  document.querySelectorAll('[data-share]').forEach(button => button.addEventListener('click', () => {
    const menu = document.getElementById(`share-${button.dataset.share}`); menu.hidden = !menu.hidden;
    button.setAttribute('aria-expanded', String(!menu.hidden));
  }));
  document.querySelectorAll('[data-copy]').forEach(button => button.addEventListener('click', async () => {
    const page = pageFor(state.teams[Number(button.dataset.copy)].current);
    try { await navigator.clipboard.writeText(siteUrl(page)); button.textContent = 'Copied'; }
    catch (_) { window.prompt('Copy this station link:', siteUrl(page)); }
  }));
  document.querySelectorAll('[data-delete]').forEach(button => button.addEventListener('click', () => {
    const index = Number(button.dataset.delete), team = state.teams[index];
    if (!confirm(`Archive ${team.name} and remove it from this dashboard?`)) return;
    state.teams.splice(index, 1); save(); draw();
  }));
}
document.getElementById('reset').addEventListener('click', () => {
  if (confirm('End this game and return to setup? The team progress saved in this browser will be cleared.')) {
    localStorage.removeItem(storageKey); location.href = 'index.html';
  }
});
draw();
""".replace("PAGE_MANIFEST", pages_json).replace("GAME_SLUG", game_json)
    theme = render_game_theme(game["styles"])
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{escape(game["title"])} — Team monitoring</title>
<link rel="stylesheet" href="../../site.css"><style>{theme}{HOST_CSS}</style></head><body><main>
<h1>{escape(game["title"])}: team monitoring</h1><p class="muted">Each team has its own station order. Assign the next station, share its link, and mark it complete when the team reports back.</p>
<p><a class="button" href="team-setup.html">Add new team</a></p>
<section class="panel"><div class="table-wrap"><table><thead><tr><th>Team and game flow</th><th>Completed sites</th><th>Current site</th><th>Next site</th><th>Station actions</th><th>Team actions</th></tr></thead><tbody id="teamRows"></tbody></table></div></section>
<p><a class="button secondary" href="../../{escape(game["slug"])}/index.html" target="_blank" rel="noopener">Open full game site</a> <button id="reset" class="secondary" type="button">End game / new setup</button></p>
<script>{script}</script></main></body></html>'''


def render_host_monitor_connected(game: dict, backend_url: str = "") -> str:
    """Render the host dashboard with Apps Script synchronization."""
    manifest = [
        {"id": item["slug"], "title": item["menu_title"],
         "path": f'../../stations/{game["slug"]}/{item["slug"]}/'}
        for item in game["pages"]
    ]
    pages_json = json.dumps(manifest, ensure_ascii=False).replace("<", "\\u003c")
    game_json = json.dumps(game["slug"])
    backend_json = json.dumps(backend_url)
    script = r"""
const pages=PAGE_MANIFEST, gameSlug=GAME_SLUG, backendUrl=BACKEND_URL, storageKey='mystery-host-v2:'+GAME_SLUG;
const esc=v=>String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const query=new URLSearchParams(location.search);
const load=()=>{try{return JSON.parse(localStorage.getItem(storageKey)||'null')}catch(_){return null}};
let state=load()||(query.get('session')?{sessionId:query.get('session'),teams:[]}:null), responses=[];
const pendingArchives=new Map();
const archiveStatus=message=>{document.getElementById('archiveStatus').textContent=message};
const pageFor=id=>pages.find(p=>p.id===id);
const sid=()=>state&&(state.sessionId||query.get('session'));
const save=()=>localStorage.setItem(storageKey,JSON.stringify(state));
const post=data=>backendUrl&&fetch(backendUrl,{method:'POST',mode:'no-cors',keepalive:true,headers:{'Content-Type':'text/plain;charset=UTF-8'},body:JSON.stringify(data)}).catch(()=>{});
const stationUrl=(page,team)=>{const u=new URL(page.path,location.href);if(team&&state.sessionId){u.searchParams.set('session',state.sessionId);u.searchParams.set('team',team.id);u.searchParams.set('key',team.token)}return u.href};
function poll(){
 if(!backendUrl||!sid())return;
 const cb='mysteryRead'+Date.now()+Math.floor(Math.random()*10000),tag=document.createElement('script');
 const clean=()=>{delete window[cb];tag.remove()};
 window[cb]=data=>{clean();if(!data||!data.ok)return;responses=data.responses||[];
  const local=new Map((state.teams||[]).map(t=>[t.id,t]));
  state.teams=(data.teams||[]).map(t=>Object.assign({},local.get(t.id)||{},t,{token:(local.get(t.id)||{}).token}));
  for(const [id,pending] of pendingArchives){
    if(!state.teams.some(t=>t.id===id)){pendingArchives.delete(id);archiveStatus(pending.name+' archived. Progress and survey responses retained.')}
  }
  save();draw()};
 tag.onerror=()=>{clean();document.getElementById('syncStatus').textContent='Could not refresh from Google Sheets. Retrying…'};
 tag.src=backendUrl+'?action=read&gameSlug='+encodeURIComponent(gameSlug)+'&session='+encodeURIComponent(sid())+'&hostToken='+encodeURIComponent(state.hostToken||'')+'&callback='+cb+'&_='+Date.now();document.body.appendChild(tag)
}
function draw(){
 if(!state||!Array.isArray(state.teams)){location.replace('index.html');return}
 const rows=state.teams.map((team,i)=>{
  const flow=team.flow||[],current=pageFor(team.current),next=pageFor(flow[team.completed.length+(current?1:0)]);
  const completed=(team.completed||[]).map(pageFor).filter(Boolean).map(p=>'<span class="completed">'+esc(p.title)+'</span>').join('<br>')||'<span class="empty">None yet</span>';
  const route=flow.map((id,n)=>(n+1)+'. '+((pageFor(id)||{}).title||id)).join(' → ');
  const currentCell=current?'<a class="current site-link" href="'+esc(stationUrl(current,team))+'" target="_blank" rel="noopener">'+esc(current.title)+'</a>':'<span class="empty">Not assigned</span>';
  const feedback = responses.filter(r => r.teamId === team.id).map(r => {
    const suggestion = r.suggestion ? '<p class="written-feedback">' + esc(r.suggestion) + '</p>' : '';
    return '<div><div class="muted">' + esc(r.stationTitle) + '</div>'
      + '<div><strong>' + esc(r.question) + '</strong></div>'
      + ((r.answer || r.answerLabel) ? '<div>' + esc(r.answer) + ' ' + esc(r.answerLabel) + '</div>' : '') + suggestion + '</div>';
  }).join('<hr>') || '<span class="empty">No feedback yet</span>';
  const action=current?'<button class="secondary" type="button" data-complete="'+i+'">Mark complete</button> <button type="button" data-share="'+i+'" aria-expanded="false">Share current link</button><div class="share-menu" id="share-'+i+'" hidden><button class="secondary" type="button" data-copy="'+i+'">Copy link</button></div>':'<button type="button" data-assign="'+i+'"'+(next?'':' disabled')+'>Assign next station</button>';
  return '<tr><th scope="row">'+esc(team.name)+'<div class="team-route">'+esc(route)+'</div></th><td>'+completed+'</td><td>'+currentCell+'</td><td>'+(next?esc(next.title):'<span class="empty">Game complete</span>')+'</td><td>'+feedback+'</td><td>'+action+'</td><td><button class="danger" type="button" data-delete="'+i+'"'+(pendingArchives.has(team.id)?' disabled':'')+'>'+(pendingArchives.has(team.id)?'Archiving…':'Archive team')+'</button></td></tr>'
 }).join('');
 document.getElementById('teamRows').innerHTML=rows;
 document.querySelectorAll('[data-assign]').forEach(b=>b.onclick=()=>{const t=state.teams[Number(b.dataset.assign)],n=(t.flow||[])[t.completed.length];if(n&&!t.current){t.current=n;save();post({action:'assign',gameSlug:gameSlug,sessionId:sid(),hostToken:state.hostToken,teamId:t.id,stationId:n});draw()}});
 document.querySelectorAll('[data-complete]').forEach(b=>b.onclick=()=>{const t=state.teams[Number(b.dataset.complete)];if(t.current){post({action:'done',gameSlug:gameSlug,sessionId:sid(),teamId:t.id,token:t.token,stationId:t.current});t.completed.push(t.current);t.current=null;save();draw()}});
 document.querySelectorAll('[data-share]').forEach(b=>b.onclick=()=>{const m=document.getElementById('share-'+b.dataset.share);m.hidden=!m.hidden;b.setAttribute('aria-expanded',String(!m.hidden))});
 document.querySelectorAll('[data-copy]').forEach(b=>b.onclick=async()=>{const t=state.teams[Number(b.dataset.copy)],u=stationUrl(pageFor(t.current),t);try{await navigator.clipboard.writeText(u);b.textContent='Copied'}catch(_){window.prompt('Copy this station link:',u)}});
 document.querySelectorAll('[data-delete]').forEach(b=>b.onclick=async()=>{
  const i=Number(b.dataset.delete),t=state.teams[i];
  if(!t||pendingArchives.has(t.id)||!confirm('Archive '+t.name+' and remove it from the dashboard? All progress and survey responses saved in Google Sheets will be retained.'))return;
  if(!backendUrl){state.teams.splice(i,1);save();draw();archiveStatus(t.name+' removed locally. Google Sheets is not connected.');return}
  const pending={name:t.name};pendingArchives.set(t.id,pending);draw();archiveStatus('Archiving '+t.name+'…');
  // The cross-origin POST has an opaque response. Confirm via the normal read poll.
  setTimeout(()=>{if(pendingArchives.get(t.id)===pending){pendingArchives.delete(t.id);archiveStatus('Archive not yet confirmed for '+t.name+'. Check the connection and retry if the team is still visible.');draw()}},30000);
  try{
   await fetch(backendUrl,{method:'POST',mode:'no-cors',keepalive:true,headers:{'Content-Type':'text/plain;charset=UTF-8'},body:JSON.stringify({action:'archiveTeam',gameSlug:gameSlug,sessionId:sid(),hostToken:state.hostToken,teamId:t.id})});
   poll();
  }catch(_){if(pendingArchives.get(t.id)===pending){pendingArchives.delete(t.id);archiveStatus('Could not confirm archive for '+t.name+'. Check the connection and retry.');draw()}}
 });
}
document.getElementById('emailSummary').onclick=()=>{if(!backendUrl){alert('The online response service is not configured.');return}const pin=prompt('Enter the host email PIN:');if(pin){post({action:'emailSummary',gameSlug:gameSlug,sessionId:sid(),hostPin:pin});document.getElementById('emailStatus').textContent='Email request submitted. Check the host inbox; if nothing arrives, confirm the PIN and Apps Script setup.'}};
document.getElementById('reset').onclick=()=>{if(confirm('End this game and return to setup? Progress saved in this browser will be cleared.')){localStorage.removeItem(storageKey);location.href='index.html'}};
if(state)draw();
if(backendUrl){document.getElementById('syncStatus').textContent='Checking for updates every 5 seconds.';poll();setInterval(poll,5000)}
""".replace("PAGE_MANIFEST", pages_json).replace("GAME_SLUG", game_json).replace("BACKEND_URL", backend_json)
    theme = render_game_theme(game["styles"])
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{escape(game["title"])} — Team monitoring</title>
<link rel="stylesheet" href="../../site.css"><style>{theme}{HOST_CSS}</style></head><body><main>
<h1>{escape(game["title"])}: team monitoring</h1><p class="muted">Assign each team a station link. Their Done updates and survey responses appear here.</p>
<p><a class="button" href="team-setup.html?session=" id="addTeam">Add new team</a> <button id="emailSummary" class="secondary" type="button">Email survey responses</button></p>
<p id="syncStatus" class="muted">{'Shared progress and feedback sync with Google Sheets.' if backend_url else 'Google Sheets sync is not configured yet. Progress is stored only in this browser.'}</p>
<p id="emailStatus" class="muted" role="status" aria-live="polite"></p>
<p id="archiveStatus" class="muted" role="status" aria-live="polite"></p>
<section class="panel"><div class="table-wrap"><table><thead><tr><th>Team and game flow</th><th>Completed sites</th><th>Current site</th><th>Next site</th><th>Survey responses</th><th>Station actions</th><th>Team actions</th></tr></thead><tbody id="teamRows"></tbody></table></div></section>
<p><a class="button secondary" href="../../{escape(game["slug"])}/index.html" target="_blank" rel="noopener">Open full game site</a> <button id="reset" class="secondary" type="button">End game / new setup</button></p>
<script>{script}</script><script>document.getElementById('addTeam').href='team-setup.html?session='+encodeURIComponent(new URLSearchParams(location.search).get('session')||'');</script></main></body></html>'''


def read_published_game_names(path: Path) -> list[str]:
    """Read exact game-folder names selected for the public site."""
    if not path.is_file():
        raise ValueError(
            f"Published-games list not found: {path}. Create published-games.txt "
            "in the game-content repository root and list the game folders to publish."
        )
    try:
        names = [
            line.strip()
            for line in path.read_text(encoding="utf-8-sig").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path} must be saved as UTF-8 text") from exc
    if not names:
        raise ValueError(f"{path} has no game folder names. Add at least one name to publish.")
    seen: set[str] = set()
    duplicates = []
    for name in names:
        key = name.casefold()
        if key in seen:
            duplicates.append(name)
        seen.add(key)
    if duplicates:
        raise ValueError(f"{path} lists game folders more than once: {', '.join(duplicates)}")
    return names


def build_site(
    games_dir: Path,
    output_dir: Path,
    dpi: int,
    published_games_file: Path | None = None,
    apps_script_url: str = "",
) -> int:
    """Read the game folders, make website pages, and return the page count."""
    if not games_dir.is_dir():
        raise ValueError(f"Games folder does not exist: {games_dir}")

    all_game_dirs = sorted((p for p in games_dir.iterdir() if p.is_dir()), key=lambda p: p.name.casefold())
    if not all_game_dirs:
        raise ValueError(f"No game folders found in {games_dir}")
    if published_games_file:
        published_names = read_published_game_names(published_games_file)
        folders_by_name = {path.name: path for path in all_game_dirs}
        unknown_names = [name for name in published_names if name not in folders_by_name]
        if unknown_names:
            raise ValueError(
                f"These names in {published_games_file} do not match folders inside "
                f"{games_dir}: {', '.join(unknown_names)}. Use each folder's exact name."
            )
        game_dirs = [folders_by_name[name] for name in published_names]
    else:
        game_dirs = all_game_dirs

    # Check the input first so an old generated website is kept if there is a
    # naming or file problem. The script replaces only its own marked output.
    games = []
    seen_slugs = set()
    for game_dir in game_dirs:
        records = find_page_records(game_dir)
        if not records:
            print(f"Skipping {game_dir.name}: no numbered PDF, video, or external-link pages found", file=sys.stderr)
            continue
        game_slug = slugify(game_dir.name)
        if game_slug in seen_slugs:
            raise ValueError(f"Two game folder names produce the same website address: {game_slug}")
        seen_slugs.add(game_slug)
        game_title = game_dir.name.replace("_", " ").replace("-", " ").title()
        title_file = game_dir / "title.txt"
        if title_file.is_file():
            custom_title = safe_read_text(title_file)
            if custom_title:
                game_title = custom_title
        description_file = game_dir / "description.txt"
        description = safe_read_text(description_file) if description_file.is_file() else ""
        cover_image = find_cover_image(game_dir)
        styles = read_game_styles(game_dir)
        pages = []
        title_overrides = read_page_title_overrides(game_dir, records)
        for item in records:
            source_path = item["pdf"] or item.get("video") or item["link"]
            default_title = page_title_from_stem(source_path.stem)
            custom_titles = title_overrides.get(item["order"], {})
            item["title"] = custom_titles.get("banner_title") or default_title
            item["menu_title"] = custom_titles.get("menu_title") or default_title
            item["survey"] = read_survey_file(game_dir / "surveys" / f"{source_path.stem}.txt")
            item["lock_path"] = game_dir / "locks" / f"{source_path.stem}.txt"
            item["password"] = safe_read_text(item["lock_path"]) if item["lock_path"].is_file() else ""
            item["media"] = (
                find_matching_media(game_dir / "media", item["pdf"].stem)
                if item["pdf"] else ([item["video"]] if item.get("video") else [])
            )
            item["slideshow_source"] = (
                find_matching_presentation(game_dir / "media", item["pdf"].stem)
                if item["pdf"] else None
            )
            item["slideshow"] = (
                [] if item["slideshow_source"] or not item["pdf"] else
                find_slideshow_images(game_dir / "media", item["pdf"].stem)
            )
            link_file = item.get("link") or find_matching_link_file(game_dir / "media", source_path.stem)
            item["links"] = read_page_links(link_file) if link_file else {}
            item["youtube_url"] = youtube_embed_url(item["links"]["youtube"], link_file) if "youtube" in item["links"] else ""
            item["audio_url"] = item["links"].get("audio", "")
            pages.append(item)
        games.append({"dir": game_dir, "slug": game_slug, "title": game_title,
                      "description": description, "cover": cover_image,
                      "styles": styles, "pages": pages})

    if not games:
        raise ValueError("No game folders with numbered pages were found.")

    # All input folders are valid, so it is now safe to rebuild the output.
    prepare_output(output_dir)
    (output_dir / "index.html").write_text(
        render_root_redirect(games[0]["slug"], games[0]["pages"][0]["slug"]),
        encoding="utf-8",
    )
    for game in games:
        game_out = output_dir / game["slug"]
        image_dir = game_out / "images"
        media_dir = game_out / "media"
        image_dir.mkdir(parents=True, exist_ok=True)
        media_dir.mkdir(parents=True, exist_ok=True)
        (game_out / "theme.css").write_text(render_game_theme(game["styles"]), encoding="utf-8")
        cover_name = None
        if game["cover"]:
            cover_name = game["cover"].name
            shutil.copy2(game["cover"], game_out / cover_name)

        page_titles = []
        # Turn each PDF page into an image the browser can display.
        for item in game["pages"]:
            item["images"] = (
                build_page_images(item["pdf"], image_dir, item["slug"], dpi)
                if item["pdf"] else []
            )
            copied_media = []
            for source in item["media"]:
                safe_name = f"{item['slug']}{source.suffix.lower()}"
                shutil.copy2(source, media_dir / safe_name)
                copied_media.append(safe_name)
            item["copied_media"] = copied_media
            copied_slides = []
            for index, source in enumerate(item["slideshow"], start=1):
                safe_name = f"{item['slug']}-slide-{index:03d}{source.suffix.lower()}"
                shutil.copy2(source, media_dir / safe_name)
                copied_slides.append(safe_name)
            if item["slideshow_source"]:
                copied_slides = render_uploaded_slideshow(
                    item["slideshow_source"], media_dir, item["slug"], dpi,
                )
            item["copied_slideshow"] = copied_slides
            page_titles.append((item["slug"], item["title"]))

        (game_out / "index.html").write_text(
            render_game_index(
                game["title"], game["description"], game["slug"], game["pages"], cover_name,
            ),
            encoding="utf-8",
        )
        for index, item in enumerate(game["pages"]):
            previous_slug = game["pages"][index - 1]["slug"] if index > 0 else None
            next_slug = game["pages"][index + 1]["slug"] if index + 1 < len(game["pages"]) else None
            (game_out / f"{item['slug']}.html").write_text(
                render_game_page(
                    game["title"], item["title"], item["slug"], item["images"],
                    item["copied_media"], item["copied_slideshow"], item["youtube_url"], item["audio_url"], item["password"], previous_slug, next_slug,
                    game["pages"], cover_name, game_slug=game["slug"],
                ),
                encoding="utf-8",
            )
            # A station copy has no game menu or previous/next links. Its media
            # is colocated so the shared URL opens only the assigned clue.
            station_id = item["slug"]
            station_out = output_dir / "stations" / game["slug"] / station_id
            station_images = station_out / "images"
            station_media = station_out / "media"
            station_images.mkdir(parents=True, exist_ok=True)
            station_media.mkdir(parents=True, exist_ok=True)
            for image_name in item["images"]:
                shutil.copy2(image_dir / image_name, station_images / image_name)
            for slide_name in item["copied_slideshow"]:
                shutil.copy2(media_dir / slide_name, station_media / slide_name)
            for media_name in item["copied_media"]:
                shutil.copy2(media_dir / media_name, station_media / media_name)
            (station_out / "theme.css").write_text(render_game_theme(game["styles"]), encoding="utf-8")
            if cover_name:
                shutil.copy2(game_out / cover_name, station_out / cover_name)
            (station_out / "index.html").write_text(
                render_game_page(
                    game["title"], item["title"], item["slug"], item["images"],
                    item["copied_media"], item["copied_slideshow"], item["youtube_url"],
                    item["audio_url"], item["password"], None, None,
                    [item], cover_name, station=True, game_slug=game["slug"],
                    survey=item["survey"], backend_url=apps_script_url,
                ),
                encoding="utf-8",
            )

        host_out = output_dir / "host" / game["slug"]
        host_out.mkdir(parents=True, exist_ok=True)
        (host_out / "index.html").write_text(render_host_dashboard(game, apps_script_url), encoding="utf-8")
        (host_out / "team-setup.html").write_text(render_host_team_setup(game, apps_script_url), encoding="utf-8")
        (host_out / "monitor.html").write_text(render_host_monitor_connected(game, apps_script_url), encoding="utf-8")
    host_root = output_dir / "host"
    host_root.mkdir(parents=True, exist_ok=True)
    (host_root / "index.html").write_text(render_host_hub(games), encoding="utf-8")
    return sum(len(game["pages"]) for game in games)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate static mystery-game pages from numbered PDFs.")
    parser.add_argument("--games-dir", type=Path, default=Path("games"), help="Folder containing one folder per game (default: games)")
    parser.add_argument("--output-dir", type=Path, default=Path("site"), help="Generated site folder (default: site)")
    parser.add_argument("--published-games-file", type=Path, help="Optional UTF-8 list of exact game-folder names to include")
    parser.add_argument("--apps-script-url", default="", help="Optional deployed Google Apps Script web-app URL for shared progress and feedback")
    parser.add_argument("--dpi", type=int, default=150, help="PDF render resolution (default: 150 DPI)")
    args = parser.parse_args()

    if args.dpi < 72 or args.dpi > 300:
        parser.error("--dpi must be between 72 and 300")

    try:
        count = build_site(
            args.games_dir.resolve(), args.output_dir.resolve(), args.dpi,
            args.published_games_file.resolve() if args.published_games_file else None,
            args.apps_script_url,
        )
    except (OSError, ValueError) as exc:
        print(f"Build stopped: {exc}", file=sys.stderr)
        return 1

    print(f"Built {count} pages from PDFs and media files for {args.output_dir.resolve()}")
    print("The output folder is ready for a separate GitHub Pages publishing workflow.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())