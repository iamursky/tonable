"""Production guides that the music_guide tool returns, one Markdown file per topic.

They are written in Tonable's own words from the sources in docs/knowledge.md. Do not
paste text from a source: most of them are free to read but not free to copy.
"""

from importlib.resources import files

TOPICS = (
    "workflow",
    "drums",
    "harmony",
    "melody_bass",
    "sound",
    "arrangement",
    "mix",
    "genres",
)


def read(topic):
    return files(__name__).joinpath(f"{topic}.md").read_text(encoding="utf-8")
