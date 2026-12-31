# SPDX-License-Identifier: Apache-2.0
"""Generate the site-level 404 page for versioned report sites."""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

BEGIN = "<!-- livingproof-versioned-reports-404:begin -->"
END = "<!-- livingproof-versioned-reports-404:end -->"


def _script(relative: str, has_existing: bool) -> str:
    encoded = json.dumps(relative).replace("<", "\\u003c")
    script = (
        "<script>(function(){"
        f"var reports={encoded};"
        "var path=location.pathname;"
        "var marker='/'+reports+'/';"
        "var index=path.indexOf(marker);"
        "while(index>=0&&path.slice(0,index).split('/').pop()==='docs'){"
        "index=path.indexOf(marker,index+1);}"
        "var root=null,missing=false;"
        "if(index>=0){root=path.slice(0,index);missing=true;}"
        "else{var preview=path.match(/^(.*?\\/pr\\/[^/]+)\\//);"
        "if(preview){root=preview[1];}"
        "else{var canonical=document.querySelector('link[rel=canonical]');"
        "if(canonical&&canonical.href){try{var u=new URL(canonical.href);"
        "root=u.pathname.replace(/404([.]html)?$/,'').replace(/\\/$/,'');}catch(e){}}}}"
        "var link=document.getElementById('livingproof-versioned-reports-link');"
        "if(link){if(root!==null){link.setAttribute('href',root+'/'+reports+'/');}"
        "else{var parts=path.split('/');parts.splice(2);link.setAttribute('href',parts.join('/')+'/'+reports+'/');}}"
        "var heading=document.getElementById('livingproof-versioned-reports-heading');"
        "var detail=document.getElementById('livingproof-versioned-reports-detail');"
        "if(!missing&&HAS_EXISTING){var own=document.getElementById('livingproof-versioned-reports-404');if(own){own.style.display='none';}}else if(!missing&&heading&&detail){"
        "heading.textContent='Page not found';"
        "detail.textContent='The requested page could not be found.';"
        "}"
        "else if(missing){"
        "var original=document.getElementById('livingproof-versioned-reports-404');"
        "if(original&&original.parentNode){"
        "Array.prototype.forEach.call(original.parentNode.children,function(child){"
        "if(child!==original&&child.tagName!=='SCRIPT'&&child.tagName!=='STYLE'){"
        "child.style.display='none';}});}"
        "document.title='Report no longer published';"
        "}"
        "})();</script>"
    )
    return script.replace("HAS_EXISTING", "true" if has_existing else "false")


def not_found_page(existing: str | None, relative: str) -> str:
    """Return a styled 404 page, preserving an existing site's unrelated 404 content."""
    standalone = "<!doctype html>\n<!-- livingproof-versioned-reports-404:standalone -->"
    has_existing = bool(existing) and not (existing or "").startswith(standalone)
    notice = (
        f"{BEGIN}"
        '<style id="livingproof-versioned-reports-404-style">'
        "#livingproof-versioned-reports-404{box-sizing:border-box;max-width:48rem;"
        "margin:3rem auto;padding:2rem;border:1px solid #d7dce2;border-radius:12px;"
        "background:#fff;color:#17202a;font-family:system-ui,-apple-system,sans-serif;"
        "line-height:1.5;width:calc(100% - 2rem)}"
        "#livingproof-versioned-reports-404 h1{margin:0 0 1rem;font-size:1.8rem}"
        "#livingproof-versioned-reports-404 a{color:#0759c7;font-weight:600}"
        "</style>"
        '<main id="livingproof-versioned-reports-404">'
        '<p style="margin:0 0 .5rem;font-weight:600">Living Proof Labs</p>'
        '<h1 id="livingproof-versioned-reports-heading">'
        "This versioned report is no longer published</h1>"
        '<p id="livingproof-versioned-reports-detail">'
        "The requested report may have been removed by the report retention settings "
        "or the site size limit.</p>"
        '<p><a id="livingproof-versioned-reports-link" '
        f'href="/{html.escape(relative, quote=True)}/">'
        "View published reports by version</a></p>"
        "</main>" + _script(relative, has_existing) + f"{END}"
    )
    if existing and BEGIN in existing and END in existing:
        pattern = re.escape(BEGIN) + r".*?" + re.escape(END)
        return re.sub(pattern, lambda _: notice, existing, count=1, flags=re.DOTALL)
    if existing:
        match = re.search(r"<body\b[^>]*>", existing, flags=re.IGNORECASE)
        if match:
            return existing[: match.end()] + notice + existing[match.end() :]
        return existing + notice
    return (
        standalone + '<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>Report no longer published</title>"
        "<style>body{margin:0;background:#f6f7f9}</style></head><body>"
        + notice
        + "</body></html>\n"
    )


def prepare_not_found(site_root: Path, output: Path) -> bytes:
    from .versioned import VersionedReportError, _encode

    path = site_root / "404.html"
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise VersionedReportError(f"Cannot write the site 404 page: {path} is not a regular file.")
    relative = output.resolve().relative_to(site_root.resolve()).as_posix()
    if relative == ".":
        raise VersionedReportError("The versioned reports output cannot be the site root.")
    existing = path.read_text(encoding="utf-8") if path.exists() else None
    return not_found_page(existing, _encode(relative)).encode("utf-8")
