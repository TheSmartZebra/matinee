"""A QR code for an address of up to 106 letters: byte mode, error correction L, versions 1 to 5 (one block each)."""

DATA, CHECK = (19, 34, 55, 80, 108), (7, 10, 15, 20, 26)   # bytes of data and of error correction, by version
MASKS = (lambda r, c: (r + c) % 2, lambda r, c: r % 2, lambda r, c: c % 3, lambda r, c: (r + c) % 3, lambda r, c: (r // 2 + c // 3) % 2,
         lambda r, c: r * c % 2 + r * c % 3, lambda r, c: (r * c % 2 + r * c % 3) % 2, lambda r, c: ((r + c) % 2 + r * c % 3) % 2)
EXP = [1]
for _ in range(254):
    EXP.append(EXP[-1] << 1 ^ (0x11D if EXP[-1] & 128 else 0))
LOG = {x: i for i, x in enumerate(EXP)}


def _times(a, b):
    return EXP[(LOG[a] + LOG[b]) % 255] if a and b else 0


def _check(data, n):
    """Reed-Solomon remainder."""
    gen = [1]
    for i in range(n):
        gen = [a ^ _times(b, EXP[i]) for a, b in zip(gen + [0], [0] + gen)]
    rest = list(data) + [0] * n
    for i in range(len(data)):
        k = rest[i]
        for j, g in enumerate(gen):
            rest[i + j] ^= _times(g, k)
    return rest[-n:]


def rows(text):
    """The squares, as strings of 0 and 1, without the white border a reader needs around them."""
    b = text.encode()
    v = next((i for i, d in enumerate(DATA) if len(b) + 2 <= d), None)
    if v is None:
        raise ValueError("too long for this kind of code")
    bits = "0100" + f"{len(b):08b}" + "".join(f"{x:08b}" for x in b) + "0000"
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    data += [(0xEC, 0x11)[i % 2] for i in range(DATA[v] - len(data))]
    bits = "".join(f"{x:08b}" for x in data + _check(data, CHECK[v]))
    n = 21 + 4 * v
    m = [[None] * n for _ in range(n)]

    def square(r, c, size, dark):
        for i in range(-1, size + 1):
            for j in range(-1, size + 1):
                if 0 <= r + i < n and 0 <= c + j < n and (size == 7 or -1 < i < size and -1 < j < size):
                    m[r + i][c + j] = int(0 <= i < size and 0 <= j < size and dark(i, j))
    for i in range(8, n - 8):
        m[6][i] = m[i][6] = (i + 1) % 2
    for r, c in ((0, 0), (0, n - 7), (n - 7, 0)):
        square(r, c, 7, lambda i, j: i in (0, 6) or j in (0, 6) or 1 < i < 5 and 1 < j < 5)
    if v:
        square(n - 9, n - 9, 5, lambda i, j: i in (0, 4) or j in (0, 4) or i == j == 2)
    near = [(8, i) for i in (0, 1, 2, 3, 4, 5, 7, 8)] + [(i, 8) for i in (7, 5, 4, 3, 2, 1, 0)]            # where the mask's number is written, twice
    far = [(n - 1 - i, 8) for i in range(7)] + [(8, n - 8 + i) for i in range(8)]
    for r, c in near + far:
        m[r][c] = 0
    m[n - 8][8] = 1
    free, c, up = [], n - 1, True
    while c > 0:
        c -= c == 6
        for r in range(n - 1, -1, -1) if up else range(n):
            free += [(r, x) for x in (c, c - 1) if m[r][x] is None]
        c, up = c - 2, not up
    best = None
    for k, mask in enumerate(MASKS):
        q = [row[:] for row in m]
        for i, (r, c) in enumerate(free):
            q[r][c] = int(bits[i] if i < len(bits) else 0) ^ (mask(r, c) == 0)
        code = rest = (1 << 3 | k) << 10   # 1: error correction L
        for i in range(4, -1, -1):
            if rest >> (i + 10) & 1:
                rest ^= 0x537 << i
        code = (code | rest) ^ 0x5412
        for i in range(15):
            for r, c in (near[i], far[i]):
                q[r][c] = code >> (14 - i) & 1
        # Big patches of one colour are hard to read
        bad = sum(q[r][c] == q[r][c + 1] == q[r + 1][c] == q[r + 1][c + 1] for r in range(n - 1) for c in range(n - 1))
        if best is None or bad < best[0]:
            best = bad, q
    return ["".join(map(str, r)) for r in best[1]]
