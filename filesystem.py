import math
import hashlib

from disk_block import DiskBlock
from file_node import FileNode
from reserved_memory import ReservedMemory
from virtual_memory import VirtualMemoryManager
from scheduler import CPUScheduler


class FileSystem:
    def __init__(self, block_size=4096, total_blocks=16):
        self.block_size = block_size
        self.total_blocks = total_blocks
        self.disk = [DiskBlock(i, block_size) for i in range(total_blocks)]
        self.raid_disks = [bytearray(block_size) for _ in range(3)]
        self.io_queue = []
        self.head_pos = 53

        # Etapas 4 e 5 integradas
        self.reserved_mem = ReservedMemory(total_kb=4096)
        self.virtual_mem = VirtualMemoryManager(total_frames=128, page_size=block_size)
        self.scheduler = CPUScheduler(self)

        # Raiz '/' no Bloco 0
        self.root = FileNode("/", is_dir=True)
        self.root.parent = self.root
        self.cwd = self.root
        self.disk[0].status = "INODE_RAIZ"
        self.disk[0].owner = "Diretório '/'"
        self.disk[0].write(b"ROOT_DIR")

        # Usuários (Etapa 3)
        self.users = {
            "root": {"hash": self._hash_pw("admin123"), "group": "admin"},
            "carlos": {"hash": self._hash_pw("senha123"), "group": "devs"}
        }
        self.user = "root"
        self.group = "admin"
        self.mode = "MODO_KERNEL"

    def _resolve(self, path):
        if path == "/":
            return self.root, "", self.root
        curr = self.root if path.startswith("/") else self.cwd
        parts = [p for p in path.split("/") if p]
        for p in parts[:-1]:
            if p == "..":
                curr = curr.parent
            elif p != "." and p in curr.children and curr.children[p].is_dir:
                curr = curr.children[p]
            else:
                return None, None, None
        last = parts[-1] if parts else ""
        if last == "..":
            return curr.parent.parent, curr.parent.name, curr.parent
        return curr, last, curr.children.get(last)

    def _abs_path(self, node):
        if node == self.root:
            return "/"
        parts = []
        while node != self.root:
            parts.append(node.name)
            node = node.parent
        return "/" + "/".join(reversed(parts))

    # --- ETAPA 3 ---
    def _hash_pw(self, pw):
        return hashlib.sha256((pw + "SALT_SO").encode()).hexdigest()

    def login(self, username, password):
        print(f"> login --user {username}\nSenha: {'*' * len(password)}")
        if username in self.users and self.users[username]["hash"] == self._hash_pw(password):
            self.user = username
            self.group = self.users[username]["group"]
            self.mode = "MODO_KERNEL" if username == "root" else "MODO_USUARIO"
            print(f"Autenticado com sucesso. Usuário: '{self.user}' | Grupo: '{self.group}' | Modo: {self.mode}\n")

    def _check_acl(self, node, path, req_perm, verbose=False):
        if self.mode == "MODO_KERNEL":
            return True
        idx = 0 if self.user == node.owner else (1 if self.group == node.group else 2)
        val = int(node.perms[idx])
        allowed = (req_perm == 'r' and val >= 4) or (req_perm == 'w' and (val & 2)) or (req_perm == 'x' and (val & 1))

        if verbose or not allowed:
            rwx = "".join({'7':'rwx','6':'rw-','5':'r-x','4':'r--','3':'-wx','2':'-w-','1':'--x','0':'---'}[c] for c in node.perms)
            act = {'r': 'LEITURA', 'w': 'ESCRITA', 'x': 'EXECUÇÃO'}[req_perm]
            print(f"[SISTEMA DE SEGURANÇA - VERIFICAÇÃO DE ACL]\nObjeto      : {path}")
            print(f"Proprietário: {node.owner} (Grupo: {node.group})\nPermissões  : {rwx} ({node.perms})")
            print(f"Ação Pedida : {act} por '{self.user}' (Grupo: {self.group})\n")
            if not allowed:
                print(f"[NEGADO]: O usuário '{self.user}' não possui permissão de {act.lower()} no objeto '{path}'.")
                print("Tentativa não autorizada registrada nos logs do sistema.\n")
        return allowed

    def set_acl(self, path, owner, group, perms):
        _, _, node = self._resolve(path)
        if node and self.mode == "MODO_KERNEL":
            node.owner, node.group, node.perms = owner, group, perms

    def encrypt_file(self, path, key):
        print(f'> encrypt_file {path} --key "{key}"')
        _, _, node = self._resolve(path)
        if not node or not self._check_acl(node, path, 'w'):
            return
        key_bytes = hashlib.sha256(key.encode()).digest()
        for b_idx in self.disk[node.inode_block].pointers:
            raw = self.disk[b_idx].read()
            cipher = bytes(b ^ key_bytes[i % len(key_bytes)] for i, b in enumerate(raw))
            self.disk[b_idx].write(cipher)
        node.encrypted = True
        sample = "0x" + self.disk[self.disk[node.inode_block].pointers[0]].read()[:4].hex().upper()
        print(f"Arquivo '{path}' criptografado com sucesso.")
        print(f'Conteúdo gravado nos blocos físicos: "{sample}... (Encrypted Ciphertext)"\n')

    def antivirus_scan(self):
        print("> antivirus_scan /\n[MÓDULO DE SEGURANÇA - VARREDURA DE INTEGRIDADE]")
        files = []
        def get_files(n):
            for c in n.children.values():
                get_files(c) if c.is_dir else files.append(c)
        get_files(self.root)
        print(f"Analisando {len(files)} arquivos em busca de assinaturas maliciosas e hashes corrompidos...")

        for f in files:
            p = self._abs_path(f)
            corrupted = any(self.disk[b].calc_hash() != self.disk[b].saved_hash for b in self.disk[f.inode_block].pointers)
            if corrupted:
                print(f"\n- {p:<26}: [ALERTA] Hash do bloco difere do registro oficial!")
                print("  Resultado: Possível modificação direta não autorizada no bloco do disco.")
            else:
                tag = "[OK - Criptografado e Íntegro]" if f.encrypted else "[OK - Íntegro]"
                print(f"- {p:<26}: {tag}")
        print()

    # --- ETAPA 1 ---
    def mkdir(self, path, silent=False):
        if not silent:
            print(f"> mkdir {path}")
        parent, name, exist = self._resolve(path)
        if parent and not exist and self._check_acl(parent, self._abs_path(parent), 'w'):
            parent.children[name] = FileNode(name, is_dir=True, parent=parent, owner=self.user, group=self.group)

    def create(self, path, size_kb, silent=False):
        if not silent:
            print(f"> create {path} --size {size_kb}")
        parent, name, exist = self._resolve(path)
        if not parent or exist or not self._check_acl(parent, self._abs_path(parent), 'w'):
            return

        size_bytes = int(size_kb.upper().replace("KB", "")) * 1024
        blocks_needed = math.ceil(size_bytes / self.block_size)
        free = [b.index for b in self.disk if b.status == "LIVRE"]
        if len(free) < blocks_needed + 1:
            return print("Erro: Disco cheio.")

        fnode = FileNode(name, is_dir=False, parent=parent, owner=self.user, group=self.group)
        fnode.size = size_bytes
        abs_p = (self._abs_path(parent) + "/" + name).replace("//", "/")

        inode_idx = free.pop(0)
        data_idxs = free[:blocks_needed]
        self.disk[inode_idx].status = f"INODE_{name.split('.')[0].upper()}"
        self.disk[inode_idx].owner = f"Arquivo '{abs_p}'"
        self.disk[inode_idx].pointers = data_idxs
        self.disk[inode_idx].write(str(data_idxs).encode())
        fnode.inode_block = inode_idx

        payload = (f"DADOS_DO_ARQUIVO_{name}_".encode() * 512)[:size_bytes]
        rem = size_bytes
        for i, b_idx in enumerate(data_idxs):
            chunk = payload[i * self.block_size : i * self.block_size + min(rem, self.block_size)]
            self.disk[b_idx].status = "DADO"
            self.disk[b_idx].owner = abs_p
            self.disk[b_idx].write(chunk)
            self.io_queue.append(self.disk[b_idx].track)
            rem -= len(chunk)

        parent.children[name] = fnode

    def read_file(self, path):
        print(f"> read_file {path}")
        _, _, node = self._resolve(path)
        if node and not node.is_dir and self._check_acl(node, path, 'r', verbose=True):
            data = b"".join(self.disk[b].read() for b in self.disk[node.inode_block].pointers)
            print(f"Leitura concluída: {len(data)} bytes lidos dos blocos {self.disk[node.inode_block].pointers}.\n")

    def print_tree(self, node=None, prefix=""):
        if node is None:
            print("\n[ÁRVORE DO SISTEMA DE ARQUIVOS]\n/")
            node = self.root
        items = list(node.children.values())
        for i, child in enumerate(items):
            last = (i == len(items) - 1)
            conn = "└── " if last else "├── "
            if child.is_dir:
                print(f"{prefix}{conn}{child.name}/ [DIR]")
                self.print_tree(child, prefix + ("    " if last else "│   "))
            else:
                print(f"{prefix}{conn}{child.name} ({child.size // 1024} KB) [ARQ]")
        if node == self.root:
            print()

    def fs_status(self):
        print("> fs_status --details")
        print(f"Tamanho do Bloco de Disco: {self.block_size//1024} KB | Total de Blocos: {self.total_blocks} ({self.total_blocks*self.block_size//1024} KB)\n")
        print("[MAPA DE ALOCAÇÃO DO DISCO (Indexado)]")
        counts, frag_info = {}, {}
        for b in self.disk:
            if b.status.startswith("INODE"):
                print(f"Bloco {b.index:02d} [{b.status:<10}] : {b.owner}")
            elif b.status == "DADO":
                counts[b.owner] = counts.get(b.owner, 0) + 1
                print(f"Bloco {b.index:02d} [DADO]        : '{b.owner}' (Bloco {counts[b.owner]} - {b.used_bytes} bytes ocupados)")
                frag_info[b.owner] = (self.block_size - b.used_bytes, b.index)

        free = [b.index for b in self.disk if b.status == "LIVRE"]
        if free:
            print(f"Bloco {free[0]:02d}..{free[-1]:02d}           : [LIVRE]")

        print("\n--- RELATÓRIO DE FRAGMENTAÇÃO ---")
        for path, (frag, last_b) in frag_info.items():
            _, _, f = self._resolve(path)
            n_blocks = len(self.disk[f.inode_block].pointers)
            alloc = n_blocks * self.block_size
            print(f"Tamanho Real do Arquivo '{f.name}': {f.size} bytes ({f.size//1024} KB)")
            print(f"Espaço Alocado no Disco          : {alloc} bytes ({n_blocks} blocos de {self.block_size//1024} KB)")
            print(f"Fragmentação Interna             : {frag} bytes ({(frag/self.block_size)*100:.0f}% de desperdício no Bloco {last_b:02d})")
        print("Fragmentação Externa             : 0 bytes\nNecessidade de Compactação       : NÃO (Blocos alocados via i-node indexado)\n")

    # --- ETAPA 2 ---
    def write_file(self, path, text, custom_tracks=None):
        print(f'> write_file {path} "{text}"')
        _, _, node = self._resolve(path)
        if node and self._check_acl(node, path, 'w'):
            last_b = self.disk[node.inode_block].pointers[-1]
            self.disk[last_b].write(self.disk[last_b].read() + text.encode())
            self.io_queue.append(self.disk[last_b].track)

        reqs = custom_tracks if custom_tracks else self.io_queue
        print(f"[E/S] Requisições de leitura/escrita pendentes nas trilhas: {reqs}")
        print(f"Posição atual da cabeça de leitura: Trilha {self.head_pos}\n")
        print("--- ESCALONAMENTO DE DISCO: SSTF (Shortest Seek Time First) ---")

        curr, unvisited = self.head_pos, reqs.copy()
        order, movs, dists, total = [curr], [], [], 0
        while unvisited:
            nxt = min(unvisited, key=lambda x: abs(x - curr))
            d = abs(nxt - curr)
            movs.append(f"|{curr}-{nxt}|")
            dists.append(str(d))
            total += d
            curr = nxt
            unvisited.remove(nxt)
            order.append(curr)

        self.head_pos = curr
        self.io_queue.clear()
        print(f"Ordem de Atendimento : {' -> '.join(map(str, order))}")
        print(f"Deslocamento da Cabeça: {' + '.join(movs)}")
        print(f"Total de Movimento    : {' + '.join(dists)} = {total} trilhas\n")

    def write_raid5(self, path, size_kb):
        print(f"> write_file {path} --size {size_kb}")
        print("Arranjo Ativo: RAID 5 (3 Discos Físicos, Blocos de 4 KB)\n")
        part1 = (b"PLANILHA_PARTE_1_" * 256)[:self.block_size]
        part2 = (b"PLANILHA_PARTE_2_" * 256)[:self.block_size]
        parity = bytes(b1 ^ b2 for b1, b2 in zip(part1, part2))

        self.raid_disks[0][:] = part1
        self.raid_disks[1][:] = part2
        self.raid_disks[2][:] = parity

        name = path.split("/")[-1].split(".")[0].capitalize()
        print("[E/S - DISTRIBUIÇÃO EM DISCO]")
        print(f"Disco 1: [Bloco 01: Dados da {name} - Part 1 (4 KB)]")
        print(f"Disco 2: [Bloco 02: Dados da {name} - Part 2 (4 KB)]")
        print("Disco 3: [PARIDADE : XOR(Bloco 01, Bloco 02)]\n")
        print("[TESTE DE FALHA SIMULADO]\n- Falha forçada no Disco 2!\n")

        self.raid_disks[1] = bytearray(self.block_size)
        recovered = bytes(b1 ^ bp for b1, bp in zip(self.raid_disks[0], self.raid_disks[2]))
        self.raid_disks[1][:] = recovered
        status = "OK" if recovered == part2 else "ERRO"
        print(f"- Recuperando Bloco 02 via operação XOR: (Disco 1 XOR Disco 3) -> Reconstrução [{status}]\n")

    # --- ETAPA 4 ---
    def create_critical_process(self, name, size_kb):
        size_val = int(str(size_kb).upper().replace("KB", ""))
        print(f'> create_process --name "{name}" --size {size_val}KB --type critical')
        res = self.reserved_mem.allocate(name, size_val)
        if res:
            print(f"- Alocado de forma contígua na Área Reservada: [{res[0]/1024:.1f} MB até {res[1]/1024:.1f} MB] ({size_val} KB)\n")
        else:
            print(f"[FALHA] Não há bloco contíguo livre de {size_val} KB na Área Reservada (fragmentação externa). Use a compactação.\n")

    def terminate_critical_process(self, name):
        print(f'> terminate_process --name "{name}"')
        res = self.reserved_mem.free(name)
        if res:
            print(f"[ENCERRAMENTO DE PROCESSO CRÍTICO] Processo '{name}' finalizado.")
            print(f"Área de {res[2]} KB no intervalo [{res[0]/1024:.1f} MB a {res[1]/1024:.1f} MB] liberada na Área Reservada da RAM.\n")