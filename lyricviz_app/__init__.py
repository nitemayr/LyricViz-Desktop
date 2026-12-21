"""LyricViz: MP3 + lyrics -> square audio-reactive lyric video."""
__version__ = "1.2.0"

try:  # written by the GitHub build (see .github/workflows/build.yml); absent when running from source
    from ._build import BUILD as __build__, COMMIT as __commit__
except ImportError:
    __build__, __commit__ = "", ""


def version_string(long: bool = False) -> str:
    """'1.2.0 (build 57)', or '1.2.0 (dev)' from source; long adds the commit."""
    if not __build__:
        return f"{__version__} (dev)"
    s = f"{__version__} (build {__build__})"
    return f"{s}, commit {__commit__}" if long and __commit__ else s
