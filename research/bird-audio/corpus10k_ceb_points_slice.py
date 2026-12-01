"""Verify exact TAR members reached through a partial DEFLATE byte range."""

import hashlib
import re
import tarfile
import zlib


CODE_LENGTH_ORDER = (16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15)
MEMBER_HEADER = re.compile(rb"TR[0-9]+/[0-9]+\.flac\x00")


def huffman(lengths):
    counts = [0] * 16
    for length in lengths:
        counts[length] += 1
    counts[0] = 0
    width = max(lengths)
    if not width:
        return {}, 0
    code = 0
    starts = [0] * 16
    for length in range(1, width + 1):
        code = 2 * (code + counts[length - 1])
        if code + counts[length] > (1 << length):
            return {}, 0
        starts[length] = code
    if width != 1 and code + counts[width] != (1 << width):
        return {}, 0
    result = {}
    for symbol, length in enumerate(lengths):
        if length:
            forward = starts[length]
            starts[length] += 1
            backwards = int(f"{forward:0{length}b}"[::-1], 2)
            result[backwards, length] = symbol
    return result, width


def dynamic_blocks(compressed):
    def bits(position, size):
        byte = position >> 3
        shift = position & 7
        return (int.from_bytes(compressed[byte:byte + 3], "little") >> shift) & ((1 << size) - 1)

    last = min(len(compressed) * 8 - 4096, 4_000_000 * 8)
    for position in range(last):
        if bits(position + 1, 2) != 2:
            continue
        literals = bits(position + 3, 5) + 257
        distances = bits(position + 8, 5) + 1
        if literals > 286 or distances > 30:
            continue
        count = bits(position + 13, 4) + 4
        cursor = position + 17
        tree_lengths = [0] * 19
        for symbol in CODE_LENGTH_ORDER[:count]:
            tree_lengths[symbol] = bits(cursor, 3)
            cursor += 3
        table, width = huffman(tree_lengths)
        if not width:
            continue
        lengths = []
        while len(lengths) < literals + distances:
            window = bits(cursor, width)
            for length in range(1, width + 1):
                symbol = table.get((window & ((1 << length) - 1), length))
                if symbol is not None:
                    break
            else:
                break
            cursor += length
            if symbol < 16:
                lengths.append(symbol)
            elif symbol == 16:
                if not lengths:
                    break
                lengths.extend([lengths[-1]] * (3 + bits(cursor, 2)))
                cursor += 2
            elif symbol == 17:
                lengths.extend([0] * (3 + bits(cursor, 3)))
                cursor += 3
            else:
                lengths.extend([0] * (11 + bits(cursor, 7)))
                cursor += 7
        if len(lengths) == literals + distances and lengths[256] and (
                huffman(lengths[:literals])[0] and huffman(lengths[literals:])[0]):
            yield position


def aligned_stream(compressed, position, literal):
    shift = position & 7
    filler = (shift - 2) & 7
    # A non-final fixed block with 9-bit literals and a seven-bit end code
    # ends at the original bit alignment, even if a stored block follows.
    prefix = 0b010
    code = int(f"{400 + literal - 144:09b}"[::-1], 2)
    for index in range(filler):
        prefix |= code << (3 + 9 * index)
    prefix_width = 10 + 9 * filler
    tail = compressed[position >> 3:]
    encoded = prefix | ((int.from_bytes(tail, "little") >> shift) << prefix_width)
    aligned_bytes = (len(tail) * 8 - shift + prefix_width + 7) // 8
    return encoded.to_bytes(aligned_bytes, "little"), filler


def inflate_slice(compressed):
    for position in dynamic_blocks(compressed):
        try:
            # Deflate only emits a literal or copies bytes from the dictionary.
            # Agreement with two distinct dictionaries proves that a byte is
            # independent of the window we lack at the start of this slice.
            left_stream, filler = aligned_stream(compressed, position, 144)
            right_stream, _ = aligned_stream(compressed, position, 255)
            left = zlib.decompressobj(-15, zdict=bytes(32768)).decompress(left_stream)[filler:]
            right = zlib.decompressobj(-15, zdict=b"\xff" * 32768).decompress(right_stream)[filler:]
        except zlib.error:
            continue
        if len(left) > 65536 and len(left) == len(right):
            return position, left, right
    raise ValueError("No verifiable dynamic DEFLATE restart found within the slice")


def recover_members(path, origin):
    compressed = path.read_bytes()
    position, left, right = inflate_slice(compressed)
    proof = dict(archive_range_start=origin, archive_range_end=origin + len(compressed) - 1,
                 restart_bit=8 * origin + position,
                 archive_range_sha256=hashlib.sha256(compressed).hexdigest(),
                 dictionary_independent=True)
    for hit in MEMBER_HEADER.finditer(left):
        start = hit.start()
        header = left[start:start + 512]
        if header != right[start:start + 512]:
            continue
        try:
            entry = tarfile.TarInfo.frombuf(header, encoding="utf-8", errors="strict")
        except (tarfile.HeaderError, UnicodeError):
            continue
        end = start + 512 + entry.size
        if not entry.isfile() or entry.size <= 0 or end > len(left):
            continue
        file_data = left[start + 512:end]
        if file_data.startswith(b"fLaC") and file_data == right[start + 512:end]:
            yield entry, file_data, proof


def verify_flac_md5(path, raw):
    import soundfile as sf

    info = raw[8:42]
    if len(raw) < 42 or raw[4] & 127 or raw[5:8] != b"\x00\x00\x22" or not any(info[18:34]):
        raise ValueError("FLAC lacks an independently verifiable STREAMINFO checksum")
    geometry = int.from_bytes(info[10:18], "big")
    bits_per_sample = ((geometry >> 36) & 31) + 1
    bytes_per_sample = (bits_per_sample + 7) // 8
    digest = hashlib.md5()
    with sf.SoundFile(path) as sound:
        for frames in sound.blocks(blocksize=65536, dtype="int32", always_2d=True):
            samples = (frames.reshape(-1) >> (32 - bits_per_sample)).astype("<i4", copy=False)
            digest.update(samples.view("u1").reshape(-1, 4)[:, :bytes_per_sample].tobytes())
    if digest.digest() != info[18:34]:
        raise ValueError("Decoded samples differ from the FLAC STREAMINFO checksum")
    return digest.hexdigest()
