"""Starter catalogue of websites for many niches — only *candidates* for source discovery.

Each entry is scored against the creator's profile (embeddings), so sites from other niches simply rank
low; the feed is verified before use.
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
    may_be_empty: bool = False  # e.g. arXiv publishes nothing at weekends — an empty feed is still valid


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
    # research and open-source releases (graphics / AI)
    CatalogSite(
        "arXiv: Graphics (cs.GR)",
        "https://arxiv.org/list/cs.GR/recent",
        "https://rss.arxiv.org/rss/cs.GR",
        "computer graphics research papers rendering 3D reconstruction Gaussian splatting badania grafika",
        may_be_empty=True,
    ),
    CatalogSite(
        "arXiv: Computer Vision (cs.CV)",
        "https://arxiv.org/list/cs.CV/recent",
        "https://rss.arxiv.org/rss/cs.CV",
        "computer vision research papers image generation diffusion models AI",
        may_be_empty=True,
    ),
    CatalogSite(
        "ComfyUI — wydania (GitHub)",
        "https://github.com/comfyanonymous/ComfyUI",
        "https://github.com/comfyanonymous/ComfyUI/releases.atom",
        "ComfyUI releases Stable Diffusion FLUX node workflow AI image generation open source",
    ),
    CatalogSite(
        "Krita — wydania (GitHub)",
        "https://github.com/KDE/krita",
        "https://github.com/KDE/krita/tags.atom",
        "Krita releases digital painting open source",
    ),
    # gaming
    CatalogSite(
        "PC Gamer",
        "https://www.pcgamer.com",
        "https://www.pcgamer.com/rss/",
        "PC games news reviews hardware gaming gry",
    ),
    CatalogSite(
        "Eurogamer",
        "https://www.eurogamer.net",
        "https://www.eurogamer.net/feed",
        "video games news reviews consoles gry wideo",
    ),
    CatalogSite(
        "Polygon",
        "https://www.polygon.com",
        "https://www.polygon.com/rss/index.xml",
        "video games entertainment news reviews",
    ),
    CatalogSite(
        "Rock Paper Shotgun",
        "https://www.rockpapershotgun.com",
        "https://www.rockpapershotgun.com/feed",
        "PC gaming news reviews indie games",
    ),
    CatalogSite(
        "GRYOnline.pl", "https://www.gry-online.pl", None, "gry wideo newsy recenzje PC konsole gaming", "pl"
    ),
    # tech / hardware / smartphones
    CatalogSite(
        "The Verge",
        "https://www.theverge.com",
        "https://www.theverge.com/rss/index.xml",
        "technology news gadgets smartphones reviews",
    ),
    CatalogSite(
        "Ars Technica",
        "https://arstechnica.com",
        "https://feeds.arstechnica.com/arstechnica/index",
        "technology science IT news hardware software",
    ),
    CatalogSite(
        "Tom's Hardware",
        "https://www.tomshardware.com",
        "https://www.tomshardware.com/feeds/all",
        "PC hardware CPU GPU benchmarks components podzespoły komputerowe",
    ),
    CatalogSite(
        "GSMArena",
        "https://www.gsmarena.com",
        "https://www.gsmarena.com/rss-news-reviews.php3",
        "smartphones phones reviews specifications smartfony telefony",
    ),
    CatalogSite(
        "Spider's Web", "https://spidersweb.pl", None, "technologia smartfony nowe technologie newsy", "pl"
    ),
    CatalogSite(
        "PurePC",
        "https://www.purepc.pl",
        None,
        "podzespoły komputerowe karty graficzne procesory testy sprzęt PC",
        "pl",
    ),
    CatalogSite(
        "Benchmark.pl",
        "https://www.benchmark.pl",
        None,
        "sprzęt komputerowy smartfony testy technologia",
        "pl",
    ),
    # cooking / food
    CatalogSite(
        "Serious Eats",
        "https://www.seriouseats.com",
        None,
        "cooking recipes food science techniques gotowanie przepisy kuchnia",
    ),
    CatalogSite(
        "Bon Appétit",
        "https://www.bonappetit.com",
        "https://www.bonappetit.com/feed/rss",
        "recipes cooking food restaurants przepisy",
    ),
    CatalogSite(
        "Ania Gotuje", "https://aniagotuje.pl", None, "przepisy kulinarne obiady desery gotowanie", "pl"
    ),
    # photography / video making
    CatalogSite(
        "PetaPixel",
        "https://petapixel.com",
        "https://petapixel.com/feed/",
        "photography cameras lenses photo news fotografia aparaty obiektywy",
    ),
    CatalogSite(
        "DPReview", "https://www.dpreview.com", None, "digital cameras reviews lenses photography fotografia"
    ),
    CatalogSite(
        "Fstoppers",
        "https://fstoppers.com",
        None,
        "photography videography tutorials editing Lightroom fotografia wideo",
    ),
    CatalogSite(
        "No Film School",
        "https://nofilmschool.com",
        None,
        "filmmaking video production cinematography editing DaVinci Resolve Premiere filmowanie montaż",
    ),
    CatalogSite(
        "Fotoblogia", "https://fotoblogia.pl", None, "fotografia aparaty obiektywy porady fotograficzne", "pl"
    ),
    # music production
    CatalogSite(
        "MusicRadar",
        "https://www.musicradar.com",
        "https://www.musicradar.com/feeds/all",
        "music production gear guitars synths DAW produkcja muzyki",
    ),
    CatalogSite(
        "Attack Magazine",
        "https://www.attackmagazine.com",
        None,
        "electronic music production techniques synths sampling",
    ),
    # programming / web
    CatalogSite(
        "GitHub Blog",
        "https://github.blog",
        "https://github.blog/feed/",
        "software development programming open source developer tools programowanie",
    ),
    CatalogSite(
        "CSS-Tricks",
        "https://css-tricks.com",
        "https://css-tricks.com/feed/",
        "web development CSS front-end JavaScript",
    ),
    CatalogSite(
        "Real Python",
        "https://realpython.com",
        "https://realpython.com/atom.xml",
        "Python programming tutorials programowanie",
    ),
    CatalogSite(
        "JustJoin.it — blog",
        "https://justjoin.it/blog",
        None,
        "programowanie IT praca w IT technologie",
        "pl",
    ),
]
