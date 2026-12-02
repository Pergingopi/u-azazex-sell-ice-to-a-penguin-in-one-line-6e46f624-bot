#!/usr/bin/env python3
"""Sell Ice to a Penguin in One Line — write the pitch to entry.txt.

The program is deterministic and uses only the Python standard library.
It holds one entry line, checks it against the competition gate
(UTF-8 text, 1 to 199 characters, not only whitespace, a single line
with no leading or trailing whitespace and no trailing newline), then
writes it to ``entry.txt`` inside the output directory.

The write is atomic: the bytes go to a temporary file created inside
the same directory, are flushed to disk, forced to mode 0644 and read
back for verification, and only then renamed onto ``entry.txt``. The
output directory itself is never removed — only files inside it are
touched — because the grader mounts that directory.

Where the file goes: the ``MAKEFUN_OUTPUT_DIR`` environment variable,
when it names a non-blank path, is the output directory (created with
parents when it does not exist yet); otherwise the program writes to
``/output``.
"""

import os
import stat
import sys
import tempfile

#: The pitch. 149 characters, one sentence, no trailing newline.
#: The angle is the penguin's own courtship ritual — males propose
#: with a pebble — so the ice is sold as the upgrade to that pebble:
#: a hand-cut glacier diamond. The sale is urgent because the ring
#: melts, and that urgency is the punchline: the only engagement
#: ring with a built-in deadline. It names no snow, no cold and no
#: fish, the three jokes the judge's brief says a hundred other
#: lines will reach for.
ENTRY = (
    "Forget the pebble \u2014 propose with this hand-cut glacier "
    "diamond and she'll say yes before it melts: the only "
    "engagement ring with a built-in deadline."
)

#: Gate from the competition rules: 1 to 199 characters.
MIN_CHARS = 1
MAX_CHARS = 199

#: Fallback output directory when MAKEFUN_OUTPUT_DIR is unset.
DEFAULT_OUTPUT_DIR = "/output"

#: Prefix and suffix for the staging file inside the output directory.
TEMP_PREFIX = ".entry-"
TEMP_SUFFIX = ".tmp"

#: Mode the published entry.txt must carry so the grader can read it.
EXPECTED_MODE = 0o644


def _check_length(text):
    """Reject text outside the 1-199 character gate, or all whitespace."""
    if not MIN_CHARS <= len(text) <= MAX_CHARS:
        raise ValueError(
            "entry must be %d-%d characters, got %d"
            % (MIN_CHARS, MAX_CHARS, len(text))
        )
    if not text.strip():
        raise ValueError("entry must not be only whitespace")


def _check_shape(text):
    """Reject padding, a second line, or a missing terminator.

    The entry must arrive exactly as it will be written: no padding,
    one line only, ending in sentence punctuation.
    """
    if text != text.strip():
        raise ValueError("entry must not have leading/trailing whitespace")
    if "\n" in text or "\r" in text:
        raise ValueError("entry must be a single line")
    if text[-1] not in ".!?":
        raise ValueError("entry must end with terminal punctuation")


def _check_printable(text):
    """Reject any control character in the entry text."""
    for ch in text:
        if ord(ch) < 0x20 or ord(ch) == 0x7F:
            raise ValueError("control character in entry text")


def _encode_utf8(text):
    """Encode *text* as UTF-8, with a round-trip check it survived."""
    try:
        data = text.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("entry is not valid UTF-8 text: %s" % exc) from exc
    if data.decode("utf-8") != text:
        raise ValueError("entry failed UTF-8 round-trip check")
    return data


def check_gate(text):
    """Check *text* against the gate; return it encoded as UTF-8.

    Runs the checks in order — length, shape, printable characters,
    UTF-8 encoding — and raises ValueError with a specific message on
    the first rule the text breaks, so a failure says exactly which
    rule broke.
    """
    if not isinstance(text, str):
        raise ValueError("entry must be a string")
    _check_length(text)
    _check_shape(text)
    _check_printable(text)
    return _encode_utf8(text)


def resolve_output_dir():
    """Return the directory entry.txt will be written into.

    A non-blank MAKEFUN_OUTPUT_DIR is a request, not a hint: it is
    created when missing and a failure to create it fails loudly
    instead of silently writing somewhere else. Only a missing or
    blank variable falls back to /output.
    """
    raw = os.environ.get("MAKEFUN_OUTPUT_DIR")
    candidate = raw.strip() if raw is not None else ""
    if not candidate:
        return DEFAULT_OUTPUT_DIR
    os.makedirs(candidate, exist_ok=True)
    if not os.path.isdir(candidate):
        raise OSError("MAKEFUN_OUTPUT_DIR is not a directory: %r" % candidate)
    return candidate


def _fsync_dir(path):
    """Flush directory *path* so a rename inside it is durable."""
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _unlink_quietly(path):
    """Delete *path* if it exists; ignore every error while doing so."""
    try:
        os.unlink(path)
    except OSError:
        pass


#: A temp file older than this is stale and safe to remove.
STALE_TEMP_MAX_AGE_SECONDS = 3600


def cleanup_stale_temps(out_dir):
    """Remove stale ``.entry-*.tmp`` files from *out_dir*, best-effort.

    Only files older than one hour are removed, so a concurrent live
    run is never harmed; a file that cannot be removed is left in
    place and the run continues. Returns how many files were removed.
    """
    import time

    removed = 0
    now = time.time()
    try:
        names = os.listdir(out_dir)
    except OSError:
        return 0
    for name in names:
        if not (name.startswith(TEMP_PREFIX) and name.endswith(TEMP_SUFFIX)):
            continue
        path = os.path.join(out_dir, name)
        try:
            age = now - os.stat(path).st_mtime
        except OSError:
            continue
        if age <= STALE_TEMP_MAX_AGE_SECONDS:
            continue
        try:
            os.unlink(path)
        except OSError:
            continue
        removed += 1
    return removed


def _create_verified_temp(out_dir, data):
    """Build a temp file holding *data* and verify it by reading back.

    The temp file is created with ``O_EXCL`` semantics (via
    :func:`tempfile.mkstemp`), written, fsynced, forced to mode 0644
    and read back before the caller renames it. Returns the temp
    path; the caller owns deleting it on failure.
    """
    fd, tmp_path = tempfile.mkstemp(
        dir=out_dir, prefix=TEMP_PREFIX, suffix=TEMP_SUFFIX
    )
    try:
        os.chmod(tmp_path, EXPECTED_MODE)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp_path, EXPECTED_MODE)
        with open(tmp_path, "rb") as fh:
            if fh.read() != data:
                raise ValueError("read-back verification failed")
    except BaseException:
        _unlink_quietly(tmp_path)
        raise
    return tmp_path


def _publish_temp(tmp_path, final_path, out_dir):
    """Atomically rename *tmp_path* onto *final_path* at mode 0644.

    The directory is fsynced after the rename and again after the
    final chmod, and the resulting mode is verified, so the published
    file is both durable and exactly 0644.
    """
    os.replace(tmp_path, final_path)
    _fsync_dir(out_dir)
    os.chmod(final_path, EXPECTED_MODE)
    _fsync_dir(out_dir)
    mode = stat.S_IMODE(os.stat(final_path).st_mode)
    if mode != EXPECTED_MODE:
        raise ValueError("unexpected entry.txt mode: %s" % oct(mode))


def write_entry(out_dir, data):
    """Write *data* to entry.txt inside *out_dir*, atomically.

    A temp file is created in the same directory, written, fsynced,
    and read back for verification before os.replace moves it onto
    entry.txt. On any failure the temp file is removed — never the
    output directory, never a pre-existing entry.txt — and the
    original exception propagates. Returns the final path.
    """
    final_path = os.path.join(out_dir, "entry.txt")
    tmp_path = _create_verified_temp(out_dir, data)
    try:
        _publish_temp(tmp_path, final_path, out_dir)
    except BaseException:
        # Never leave a stale temp file behind; never delete the
        # output directory or a pre-existing entry.txt.
        _unlink_quietly(tmp_path)
        raise
    return final_path


def main():
    """Validate the entry and write it to entry.txt; return 0."""
    try:
        data = check_gate(ENTRY)
    except ValueError as exc:
        raise SystemExit("invalid entry: %s" % exc) from exc
    try:
        out_dir = resolve_output_dir()
    except OSError as exc:
        raise SystemExit("cannot use output directory: %s" % exc) from exc
    if not os.path.isdir(out_dir):
        raise SystemExit("output directory does not exist: %s" % out_dir)
    cleanup_stale_temps(out_dir)
    try:
        write_entry(out_dir, data)
    except (OSError, ValueError) as exc:
        raise SystemExit("failed to write entry.txt: %s" % exc) from exc
    return 0


if __name__ == "__main__":
    sys.exit(main())
