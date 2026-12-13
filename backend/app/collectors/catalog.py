"""Starter catalogue of websites per niche — only *candidates* for source discovery.

Each entry is scored against the creator's profile (embeddings) and its feed is verified before use.
Feed URLs may change; when `feed` fails, the site's home page is used for feed autodiscovery.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CatalogSite:
    name: str
    home: str
    feed: str | None
    about: str  # English+Polish keywords used for matching against the profile
    language: str = "en"


SITES: list[CatalogSite] = [
    # 3D / Blender
    CatalogSite(
        "BlenderNation",
        "https://www.blendernation.com",
        "https://www.blendernation.com/feed/",
        "Blender news tutorials addons 3D modelling rendering animation grafika 3D",
    ),
    CatalogSite(
        "Blender.org",
        "https://www.blender.org",
        "https://www.blender.org/feed/",
        "Blender releases official news 3D software",
    ),
    CatalogSite(
        "Blender Developers Blog",
        "https://code.blender.org",
        "https://code.blender.org/feed/",
        "Blender development new features geometry nodes EEVEE Cycles",
    ),
    CatalogSite(
        "CG Channel",
        "https://www.cgchannel.com",
        "https://www.cgchannel.com/feed/",
        "CG VFX 3D software news Maya Houdini ZBrush Substance releases",
    ),
    CatalogSite(
        "80 Level",
        "https://80.lv",
        "https://80.lv/feed/",
        "game art 3D environment art Unreal Engine breakdowns",
    ),
    CatalogSite(
        "befores & afters",
        "https://beforesandafters.com",
        "https://beforesandafters.com/feed/",
        "VFX visual effects film breakdowns",
    ),
    # graphic design / typography / 2D
    CatalogSite(
        "Creative Bloq",
        "https://www.creativebloq.com",
        "https://www.creativebloq.com/feeds/all",
        "graphic design news Photoshop Illustrator logo design branding typography projektowanie graficzne",
    ),
    CatalogSite(
        "Smashing Magazine",
        "https://www.smashingmagazine.com",
        "https://www.smashingmagazine.com/feed/",
        "web design UX typography design systems",
    ),
    CatalogSite(
        "Abduzeedo",
        "https://abduzeedo.com",
        None,
        "graphic design inspiration branding illustration typography",
    ),
    CatalogSite(
        "It's Nice That",
        "https://www.itsnicethat.com",
        None,
        "graphic design illustration branding creative industry",
    ),
    CatalogSite(
        "I Love Typography",
        "https://ilovetypography.com",
        "https://ilovetypography.com/feed/",
        "typography fonts typefaces type design typografia czcionki kroje pisma",
    ),
    CatalogSite(
        "Typewolf", "https://www.typewolf.com", None, "fonts typography font pairing typografia czcionki"
    ),
    CatalogSite(
        "Adobe Blog",
        "https://blog.adobe.com",
        None,
        "Adobe Photoshop Illustrator Premiere Firefly Creative Cloud updates features",
    ),
    CatalogSite(
        "Krita", "https://krita.org", None, "Krita digital painting free software releases rysowanie cyfrowe"
    ),
    CatalogSite(
        "Affinity / Serif",
        "https://affinity.serif.com",
        None,
        "Affinity Designer Photo Publisher graphic design software",
    ),
    CatalogSite(
        "Inkscape", "https://inkscape.org", None, "Inkscape vector graphics free software grafika wektorowa"
    ),
    # AI in graphics
    CatalogSite(
        "Hugging Face Blog",
        "https://huggingface.co/blog",
        "https://huggingface.co/blog/feed.xml",
        "AI models image generation diffusion open source machine learning",
    ),
    CatalogSite(
        "Stability AI",
        "https://stability.ai/news",
        None,
        "Stable Diffusion image generation AI art generative models",
    ),
    CatalogSite("Black Forest Labs", "https://bfl.ai", None, "FLUX image generation AI model"),
]
