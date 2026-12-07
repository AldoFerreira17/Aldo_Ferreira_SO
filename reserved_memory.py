class ReservedMemory:
    """Região Estática/Fixa da RAM (4 MB) com alocação contígua (First-Fit) e compactação."""
    def __init__(self, total_kb=4096):
        self.total_kb = total_kb
        self.segments = [[0, 1024, "Núcleo Base do SO"]]

    def allocate(self, name, size_kb):
        self.segments.sort(key=lambda s: s[0])
        cursor = 0
        for start, size, _ in self.segments:
            if start - cursor >= size_kb:
                self.segments.append([cursor, size_kb, name])
                self.segments.sort(key=lambda s: s[0])
                return cursor, cursor + size_kb
            cursor = start + size
        if self.total_kb - cursor >= size_kb:
            self.segments.append([cursor, size_kb, name])
            self.segments.sort(key=lambda s: s[0])
            return cursor, cursor + size_kb
        return None

    def free(self, name):
        for i, (start, size, proc_name) in enumerate(self.segments):
            if proc_name == name:
                self.segments.pop(i)
                return start, start + size, size
        return None

    def get_free_holes(self):
        self.segments.sort(key=lambda s: s[0])
        holes, cursor = [], 0
        for start, size, _ in self.segments:
            if start > cursor:
                holes.append((cursor, start, start - cursor))
            cursor = start + size
        if cursor < self.total_kb:
            holes.append((cursor, self.total_kb, self.total_kb - cursor))
        return holes

    def status(self):
        print("> memory_status --reserved")
        print(f"--- MAPA DA ÁREA CRÍTICA/RESERVADA DA RAM (Total: {self.total_kb // 1024} MB - Alocação Fixa) ---")
        self.segments.sort(key=lambda s: s[0])
        cursor, hole_idx = 0, 1
        for start, size, name in self.segments:
            if start > cursor:
                print(f"[{cursor/1024:.1f} MB - {start/1024:.1f} MB] : FRAGMENTO LIVRE {hole_idx:<3} ({start-cursor} KB)  [LIVRE - LACUNA]")
                hole_idx += 1
            print(f"[{start/1024:.1f} MB - {(start+size)/1024:.1f} MB] : {name:<19} ({size} KB)  [OCUPADO]")
            cursor = start + size
        if cursor < self.total_kb:
            print(f"[{cursor/1024:.1f} MB - {self.total_kb/1024:.1f} MB] : FRAGMENTO LIVRE {hole_idx:<3} ({self.total_kb-cursor} KB)  [LIVRE - LACUNA]")

        holes = self.get_free_holes()
        total_free = sum(h[2] for h in holes)
        max_contig = max((h[2] for h in holes), default=0)
        has_ext_frag = len(holes) > 1

        print("\n--- DIAGNÓSTICO DE FRAGMENTAÇÃO EXTERNA ---")
        print(f"Total de Memória Livre na Área Reservada : {total_free} KB ({total_free/1024:.1f} MB)")
        print(f"Maior Bloco Contíguo Disponível          : {max_contig} KB ({max_contig/1024:.1f} MB)")
        print(f"Fragmentação Externa Detectada           : {'SIM (' + str(len(holes)) + ' fragmentos não contíguos)' if has_ext_frag else 'NÃO'}")
        if has_ext_frag and total_free > max_contig:
            req_test = max_contig + 512
            if req_test <= total_free:
                print(f"Status: Uma requisição contígua de {req_test} KB falhará por ausência de bloco único.\n")

    def compact(self):
        print("> memory_compact --reserved\n[EXECUTANDO COMPACTAÇÃO DA ÁREA RESERVADA DA RAM]")
        print("Realocando blocos contíguos para eliminar a fragmentação externa...")
        self.segments.sort(key=lambda s: s[0])
        cursor = 0
        for seg in self.segments:
            old_start, size, name = seg
            if old_start != cursor:
                print(f"- Mapeamento de '{name}': [{old_start/1024:.1f} MB a {(old_start+size)/1024:.1f} MB] -> Ajustado para: [{cursor/1024:.1f} MB a {(cursor+size)/1024:.1f} MB]")
                seg[0] = cursor
            cursor += size

        print("\n--- MAPA APÓS COMPACTAÇÃO ---")
        for start, size, name in self.segments:
            print(f"[{start/1024:.1f} MB - {(start+size)/1024:.1f} MB] : {name:<19} ({size} KB)  [OCUPADO]")
        free_end = self.total_kb - cursor
        if free_end > 0:
            print(f"[{cursor/1024:.1f} MB - {self.total_kb/1024:.1f} MB] : Bloco Livre Contíguo ({free_end} KB) [LIVRE]")
        print(f"Resultado: Fragmentação externa eliminada. Maior bloco contíguo: {free_end} KB.\n")
