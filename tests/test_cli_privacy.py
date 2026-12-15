"""The CLI's output is meant to be shareable. It must never print filenames, folder names, or metadata values."""

from pdl import cli


def test_cli_output_has_no_names_or_values(tmp_path, media_dir, capsys):
    home = tmp_path / "home"
    cli.main(["--home", str(home), "ingest", str(media_dir), "--only", "segments"])
    cli.main(["--home", str(home), "status"])
    out = capsys.readouterr()
    text = out.out + out.err
    for leak in ["photo.jpg", "photo_copy", "nullgps", "cut.mov", "static.mp4", "trip", "backup", "SynthCam", "2024", "12.34", "65.43"]:
        assert leak not in text, f"leaked {leak!r}"
