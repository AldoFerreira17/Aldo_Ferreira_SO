import hashlib


class DiskBlock:
    def __init__(self, index, size=4096):
        self.index = index
        self.status = "LIVRE"
        self.owner = None
        self.used_bytes = 0
        self.data = bytearray(size)
        self.pointers = []
        self.saved_hash = None
        self.track = (index * 19 + 11) % 200

    def write(self, raw_bytes):
        n = min(len(raw_bytes), len(self.data))
        self.data[:n] = raw_bytes[:n]
        self.used_bytes = n
        self.saved_hash = self.calc_hash()

    def read(self):
        return bytes(self.data[:self.used_bytes])

    def calc_hash(self):
        return hashlib.sha256(self.read()).hexdigest()
