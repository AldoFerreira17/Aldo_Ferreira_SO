import math
import hashlib
import random
from collections import deque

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


class FileNode:
    def __init__(self, name, is_dir=False, parent=None, owner="root", group="admin", perms="755"):
        self.name = name
        self.is_dir = is_dir
        self.parent = parent
        self.children = {}
        self.size = 0
        self.inode_block = None
        self.owner = owner
        self.group = group
        self.perms = perms
        self.encrypted = False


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


class VirtualMemoryManager:
    """Região Dinâmica Paginada com Tabela de Páginas, Swapping real e algoritmo LRU."""
    def __init__(self, total_frames=128, page_size=4096):
        self.total_frames = total_frames
        self.page_size = page_size
        self.frames = {}      # frame_id -> {"pid": int, "proc": str, "page": int, "last_used": int, "data": bytearray}
        self.swap_space = {}  # (proc_name, page_num) -> bytearray
        self.page_tables = {} # proc_name -> {"pid": int, "size_bytes": int, "pages": {page_num: frame_id ou None}}
        self.clock = 0

    def register_page_table(self, proc_name, pid, size_bytes, num_pages=None):
        if num_pages is None:
            num_pages = max(1, math.ceil(size_bytes / self.page_size))
        self.page_tables[proc_name] = {
            "pid": pid,
            "size_bytes": size_bytes,
            "pages": {p: None for p in range(num_pages)}
        }
        return num_pages

    def map_page_direct(self, proc_name, page_num, frame_id, timestamp=0):
        pt = self.page_tables[proc_name]
        pt["pages"][page_num] = frame_id
        self.frames[frame_id] = {
            "pid": pt["pid"],
            "proc": proc_name,
            "page": page_num,
            "last_used": timestamp,
            "data": bytearray(f"DATA_{proc_name}_P{page_num}".encode())
        }

    def fill_remaining_frames(self, holder_proc="App_Render", holder_pid=102, lru_target_frame=8, lru_age=30):
        p_idx = 2
        for f_id in range(self.total_frames):
            if f_id not in self.frames:
                age = lru_age if f_id == lru_target_frame else 10
                page_no = 1 if f_id == lru_target_frame else p_idx
                self.frames[f_id] = {
                    "pid": holder_pid,
                    "proc": holder_proc,
                    "page": page_no,
                    "last_used": -age,
                    "data": bytearray(f"SWAP_DATA_PID{holder_pid}_P{page_no}".encode())
                }
                p_idx += 1

    def translate_address(self, proc_name, page_num):
        print(f"> translate_address --process {proc_name} --page {page_num}")
        print("[TRADUÇÃO DE ENDEREÇO: PÁGINA LÓGICA -> MOLDURA FÍSICA]")
        pt = self.page_tables.get(proc_name)
        frame_id = pt["pages"].get(page_num) if pt else None
        if frame_id is not None:
            self.clock += 1
            self.frames[frame_id]["last_used"] = self.clock
            print(f"Solicitação: Página Lógica {page_num} -> Mapeada na Moldura Física {frame_id} (RAM Dinâmica) [HIT]\n")
        else:
            print(f"Solicitação: Página Lógica {page_num} -> Não mapeada na RAM [PAGE FAULT]\n")

    def access_page_step(self, proc_name, page_num, current_time):
        """Acessa uma página durante um ciclo da CPU e retorna os dados do acesso para o relatório."""
        pt = self.page_tables[proc_name]
        frame_id = pt["pages"].get(page_num)

        if frame_id is not None:
            self.frames[frame_id]["last_used"] = current_time
            return {
                "status": "HIT",
                "frame": frame_id,
                "page": page_num,
                "pid": pt["pid"],
                "time": current_time
            }

        # Page Fault: verifica moldura livre ou aplica LRU real
        free_frames = [f for f in range(self.total_frames) if f not in self.frames]
        victim_info = None
        if free_frames:
            chosen_frame = free_frames[0]
        else:
            victim_frame = min(self.frames.keys(), key=lambda f: self.frames[f]["last_used"])
            victim = self.frames[victim_frame]
            idle_time = current_time - victim["last_used"]
            victim_info = {
                "pid": victim["pid"],
                "proc": victim["proc"],
                "page": victim["page"],
                "idle": idle_time,
                "frame": victim_frame
            }
            self.swap_space[(victim["proc"], victim["page"])] = victim["data"]
            if victim["proc"] in self.page_tables and victim["page"] in self.page_tables[victim["proc"]]["pages"]:
                self.page_tables[victim["proc"]]["pages"][victim["page"]] = None
            chosen_frame = victim_frame

        restored = self.swap_space.pop((proc_name, page_num), bytearray(f"DATA_{proc_name}_P{page_num}".encode()))
        self.frames[chosen_frame] = {
            "pid": pt["pid"],
            "proc": proc_name,
            "page": page_num,
            "last_used": current_time,
            "data": restored
        }
        pt["pages"][page_num] = chosen_frame
        return {
            "status": "PAGE FAULT (NEW)",
            "frame": chosen_frame,
            "page": page_num,
            "pid": pt["pid"],
            "time": current_time,
            "victim": victim_info
        }


# ==========================================
# ETAPA 5: PCB, THREADS/MUTEX E ESCALONADOR
# ==========================================
class Mutex:
    def __init__(self, name):
        self.name = name
        self.locked = False
        self.owner_thread = None
        self.wait_queue = deque()

    def acquire(self, thread_name, pid, timestamp):
        print(f"[t={timestamp}ms] Thread {thread_name} (PID {pid}) tenta acessar Região Crítica ('{self.name}').")
        if not self.locked:
            self.locked = True
            self.owner_thread = thread_name
            print(f"        Mutex [LIVRE] -> {thread_name} adquire o Mutex [BLOQUEADO].")
            return True
        else:
            self.wait_queue.append(thread_name)
            print(f"        Mutex [BLOQUEADO por {self.owner_thread}]!")
            print(f"        - Mudança de Estado de {thread_name}: EXECUTANDO -> BLOQUEADO (Aguardando Mutex).\n")
            return False

    def release(self, thread_name):
        if self.owner_thread == thread_name:
            self.locked = False
            self.owner_thread = None
            if self.wait_queue:
                next_t = self.wait_queue.popleft()
                self.locked = True
                self.owner_thread = next_t
                return next_t
        return None


class ProcessControlBlock:
    def __init__(self, pid, name, burst, priority, proc_type="normal", arrival=0,
                 syscall_at=None, syscall_dur=0, syscall_type="read_disk", random_syscall=False, page_seq=None):
        self.pid = pid
        self.name = name
        self.burst = burst
        self.remaining = burst
        self.priority = priority
        self.proc_type = proc_type
        self.arrival = arrival
        self.state = "NOVO"

        # Syscall embutida
        self.syscall_at = syscall_at       # Tempo de CPU executado em que dispara a syscall
        self.syscall_dur = syscall_dur     # Duração do bloqueio de E/S
        self.syscall_type = syscall_type
        self.random_syscall = random_syscall
        self.syscall_triggered = False
        self.unblock_time = None

        # Execução e métricas
        self.executed_cpu = 0
        self.completion_time = 0
        self.page_seq = page_seq if page_seq else [0, 1, 2]
        self.threads = ["T1", "T2"]


class CPUScheduler:
    """Escalonador Combinado (Filas de Prioridade + Round-Robin) com eventos reais de Syscall."""
    def __init__(self, fs_ref):
        self.fs = fs_ref
        self.processes = {}
        self.next_pid = 101

    def create_process(self, name, burst_ms, priority=1, proc_type="normal", syscall_spec=None, page_seq=None, arrival=0):
        pid = self.next_pid
        self.next_pid += 1

        sys_at, sys_dur, sys_type, is_random = None, 0, "read_disk", False
        if syscall_spec:
            if syscall_spec == "random":
                is_random = True
                # Dispara evento aleatório se necessário na simulação
            elif "at" in syscall_spec:
                # Ex: "read_disk at 3ms (duration: 4ms)"
                parts = syscall_spec.replace("(", "").replace(")", "").replace(":", "").split()
                sys_type = parts[0]
                sys_at = int(parts[2].replace("ms", ""))
                sys_dur = int(parts[4].replace("ms", ""))

        pcb = ProcessControlBlock(
            pid=pid, name=name, burst=burst_ms, priority=priority, proc_type=proc_type,
            arrival=arrival, syscall_at=sys_at, syscall_dur=sys_dur, syscall_type=sys_type,
            random_syscall=is_random, page_seq=page_seq
        )
        pcb.state = "PRONTO"
        self.processes[name] = pcb

        # Integra com Etapa 4: gera Tabela de Páginas na Memória Virtual
        num_pages = max(8, (max(pcb.page_seq) + 1) if pcb.page_seq else 4)
        self.fs.virtual_mem.register_page_table(name, pid, size_bytes=num_pages * 4096, num_pages=num_pages)

        prio_label = "Alta" if priority == 1 else ("Média" if priority == 2 else "Baixa")
        print(f'> create_process --name "{name}" --burst {burst_ms}ms --priority {priority}' + (f' --syscall "{syscall_spec}"' if syscall_spec else ''))
        print(f"[CRIAÇÃO DE PROCESSO] PID: {pid} | Nome: {name} | Prioridade: {priority} ({prio_label})")
        print("Alocação     : Memória Virtual Paginada (Tabela de Páginas criada)")
        if is_random:
            print("Syscall/I/O  : Evento Aleatório Habilitado")
        elif sys_at is not None:
            print(f"Syscall/I/O  : Agendada para t={sys_at}ms (Duração do Bloqueio: {sys_dur}ms)")
        print(f"Estado Inicial: {pcb.state}\n")
        return pcb

    def run_steps_with_memory(self, proc_name, steps):
        print(f"> run_simulation --process {proc_name} --steps {steps}\n")
        pcb = self.processes[proc_name]
        pcb.state = "EXECUTANDO"
        access_log = []

        for step in range(1, steps + 1):
            page_to_access = pcb.page_seq[(step - 1) % len(pcb.page_seq)]
            res = self.fs.virtual_mem.access_page_step(proc_name, page_to_access, current_time=step)
            access_log.append(res)

            print(f"--- STEP {step} (t={step}ms) | Executando PID {pcb.pid} ---")
            if res["status"] == "HIT":
                print(f"CPU acessa: Página Lógica {page_to_access:02d} -> [RAM: Moldura {res['frame']:02d} - HIT] | Histórico LRU: Pág {page_to_access:02d} atualizada (t={step}ms)\n")
            else:
                print(f"CPU acessa: Página Lógica {page_to_access:02d} -> [PAGE FAULT!]")
                if res["victim"]:
                    v = res["victim"]
                    print(f"Substituição LRU: Página Lógica {v['page']:02d} do PID {v['pid']} (não usada há {v['idle']}ms) removida para o Swap.")
                print(f"Página Lógica {page_to_access:02d} alocada na Moldura {res['frame']:02d}.\n")

        print("[RESUMO DA GERÊNCIA DE MEMÓRIA (RAM DINÂMICA)]")
        print("+------------------+---------------+-------------------+---------------------+")
        print("| Moldura RAM (F)  | Processo/Pág  | Estado de Acesso  | Último Acesso (LRU) |")
        print("+------------------+---------------+-------------------+---------------------+")
        for r in access_log:
            f_col = f"Moldura {r['frame']:02d}".center(18)
            p_col = f"PID {r['pid']} / P{r['page']}".center(15)
            s_col = f" {r['status']:<18}"
            t_col = f" t = {r['time']} ms".ljust(21)
            print(f"|{f_col}|{p_col}|{s_col}|{t_col}|")
        print("+------------------+---------------+-------------------+---------------------+\n")

        # Verifica bloqueio automático por Syscall agendada neste instante
        if pcb.syscall_at == steps:
            pcb.state = "BLOQUEADO"
            unblock_t = steps + pcb.syscall_dur
            # Gera requisição real de trilha no disco da Etapa 2
            self.fs.io_queue.append((pcb.pid * 23) % 200)
            print(f"--- CONTINUAÇÃO DA EXECUÇÃO (t={steps}ms) ---")
            print(f"[SYSCALL DETECTADA]: PID {pcb.pid} atingiu a instrução de leitura de disco agendada para t={steps}ms!")
            print("- Mudança de Estado: EXECUTANDO -> BLOQUEADO (E/S de Disco).")
            print(f"- Tempo de Retorno Previsto do Bloqueio: {pcb.syscall_dur}ms (Desbloqueio em t={unblock_t}ms).")
            print("- CPU liberada -> Escalonador seleciona próximo processo da Fila de Pronto.\n")

    def demonstrate_thread_mutex(self, proc_name):
        pcb = self.processes[proc_name]
        mutex = Mutex("Buffer_Video")
        print(f"[CONCORRÊNCIA DE THREADS EM PID {pcb.pid}]")
        mutex.acquire("T1", pcb.pid, timestamp=4)
        mutex.acquire("T2", pcb.pid, timestamp=5)
        mutex.release("T1")

    def schedule_priority_rr(self, proc_list, quantum=2):
        print(f"> schedule --algorithm Priority_RR --quantum {quantum}ms")
        # Reseta estado dos processos participantes para iniciar o escalonamento limpo
        queues = {}
        for p in proc_list:
            p.remaining = p.burst
            p.executed_cpu = 0
            p.state = "PRONTO"
            p.syscall_triggered = False
            p.unblock_time = None
            queues.setdefault(p.priority, deque()).append(p)

        print("Fila de Pronto Inicial:")
        for prio in sorted(queues.keys()):
            label = "Alta" if prio == 1 else ("Média" if prio == 2 else "Baixa")
            desc = ", ".join(f"PID {p.pid} (Burst {p.burst}ms)" for p in queues[prio])
            print(f"- Prioridade {prio} ({label:<5}): [{desc}]")
        print("\n--- LINHA DO TEMPO DA CPU ---")

        time = 0
        blocked = []
        context_switches = 0
        busy_time = 0
        last_pid = None
        total_procs = len(proc_list)
        finished = 0

        while finished < total_procs:
            # 1. Desbloqueia processos cuja E/S encerrou no instante atual
            for b_proc in list(blocked):
                if b_proc.unblock_time <= time:
                    blocked.remove(b_proc)
                    b_proc.state = "PRONTO"
                    queues[b_proc.priority].append(b_proc)
                    print(f"[{time}ms]       Evento E/S: PID {b_proc.pid} encerra leitura -> Estado BLOQUEADO -> PRONTO")

            # 2. Escolhe a fila de maior prioridade (menor número) não vazia
            active_prio = next((pr for pr in sorted(queues.keys()) if queues[pr]), None)
            if active_prio is None:
                time += 1
                continue

            curr = queues[active_prio].popleft()
            if last_pid is not None and last_pid != curr.pid:
                context_switches += 1
            last_pid = curr.pid
            curr.state = "EXECUTANDO"

            start_slice = time
            q_used = 0
            event_note = ""

            while q_used < quantum and curr.remaining > 0:
                time += 1
                q_used += 1
                curr.remaining -= 1
                curr.executed_cpu += 1
                busy_time += 1

                # Verifica se algum processo bloqueado acorda no meio do slice
                for b_proc in list(blocked):
                    if b_proc.unblock_time == time:
                        blocked.remove(b_proc)
                        b_proc.state = "PRONTO"
                        queues[b_proc.priority].append(b_proc)

                # Verifica disparo de Syscall embutida
                if curr.syscall_at is not None and not curr.syscall_triggered and curr.executed_cpu == curr.syscall_at:
                    curr.syscall_triggered = True
                    curr.state = "BLOQUEADO"
                    curr.unblock_time = time + curr.syscall_dur
                    blocked.append(curr)
                    event_note = f"Dispara Syscall -> Estado BLOQUEADO (até t={curr.unblock_time}ms)"
                    break

            if curr.remaining == 0:
                curr.state = "CONCLUÍDO"
                curr.completion_time = time
                finished += 1
                extra = " (Fila P1 VAZIA)" if (active_prio == 1 and not queues[1] and not any(b.priority == 1 for b in blocked)) else ""
                event_note = f"PID {curr.pid} CONCLUÍDO!{extra}"
            elif curr.state == "EXECUTANDO":
                curr.state = "PRONTO"
                queues[curr.priority].append(curr)
                event_note = f"Quantum {quantum}ms expirou -> Volta p/ Fila P{curr.priority}"

            print(f"[{start_slice:2d}ms -{time:2d}ms] Executando PID {curr.pid} | {event_note}")
            # Se um evento E/S ocorreu exatamente no fim do slice, exibe no log
            for b_proc in list(blocked):
                if b_proc.unblock_time == time:
                    blocked.remove(b_proc)
                    b_proc.state = "PRONTO"
                    queues[b_proc.priority].append(b_proc)
                    print(f"[{time}ms]       Evento E/S: PID {b_proc.pid} encerra leitura -> Estado BLOQUEADO -> PRONTO")

        print("\n================ METRICAS FINAIS DO ESCALONADOR ================")
        print("+----------+------------+---------------+-------------------+---------------------+")
        print("| Processo | Prioridade | Tempo Chegada | Tempo Espera (WT) | Turnaround Time(TAT)|")
        print("+----------+------------+---------------+-------------------+---------------------+")

        total_wt, total_tat = 0, 0
        for p in proc_list:
            tat = p.completion_time - p.arrival
            # Tempo de espera na fila de pronto (descontando CPU e tempo de bloqueio de I/O)
            wt = max(0, tat - p.burst - (p.syscall_dur if p.syscall_triggered else 0))
            total_wt += wt
            total_tat += tat
            print(f"| PID {p.pid:<5}|     {p.priority:<7}|      {p.arrival:<2} ms    |        {wt:<2} ms      |        {tat:<2} ms        |")

        print("+----------+------------+---------------+-------------------+---------------------+\n")
        awt = total_wt / total_procs
        att = total_tat / total_procs
        cpu_util = (busy_time / time) * 100 if time > 0 else 100.0
        print(f"- Tempo Médio de Espera (AWT)  : {awt:.2f} ms")
        print(f"- Tempo Médio de Retorno (ATT) : {att:.2f} ms")
        print(f"- Trocas de Contexto Totais    : {context_switches} trocas")
        print(f"- Utilização Global da CPU     : {cpu_util:.0f}%\n")
        print("========================================================================")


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

    def terminate_critical_process(self, name):
        print(f'> terminate_process --name "{name}"')
        res = self.reserved_mem.free(name)
        if res:
            print(f"[ENCERRAMENTO DE PROCESSO CRÍTICO] Processo '{name}' finalizado.")
            print(f"Área de {res[2]} KB no intervalo [{res[0]/1024:.1f} MB a {res[1]/1024:.1f} MB] liberada na Área Reservada da RAM.\n")


if __name__ == "__main__":
    fs = FileSystem(block_size=4096, total_blocks=16)

    # ================= ETAPA 1 =================
    fs.mkdir("/sistema")
    fs.mkdir("/sistema/logs")
    fs.create("/sistema/logs/app.log", "10KB")
    fs.print_tree()
    fs.fs_status()

    # ================= ETAPA 2 =================
    fs.write_file("/sistema/logs/app.log", "Novo Registro", custom_tracks=[98, 183, 37, 122, 14])
    fs.mkdir("/dados", silent=True)
    fs.write_raid5("/dados/planilha.csv", "8KB")

    # ================= ETAPA 3 =================
    fs.create("/sistema/config.sys", "4KB", silent=True)
    fs.set_acl("/sistema/config.sys", "root", "admin", "750")
    fs.mkdir("/home", silent=True)
    fs.mkdir("/home/carlos", silent=True)
    fs.set_acl("/home/carlos", "carlos", "devs", "755")
    fs.create("/home/carlos/segredo.txt", "2KB", silent=True)
    fs.set_acl("/home/carlos/segredo.txt", "carlos", "devs", "700")

    fs.login("carlos", "senha123")
    fs.read_file("/sistema/config.sys")
    fs.encrypt_file("/home/carlos/segredo.txt", "MinhaChave123")

    bloco_alvo = fs.disk[fs.root.children["sistema"].children["logs"].children["app.log"].inode_block].pointers[0]
    fs.disk[bloco_alvo].data[:15] = b"DADO_CORROMPIDO"
    fs.antivirus_scan()

    # ================= ETAPA 4 =================
    fs.login("root", "admin123")
    fs.create_critical_process("Kernel_DiskDriver", "512KB")
    fs.create_critical_process("Kernel_NetDriver", "1024KB")
    fs.create_critical_process("Kernel_CryptoEngine", "512KB")
    fs.terminate_critical_process("Kernel_NetDriver")
    fs.reserved_mem.status()
    fs.reserved_mem.compact()

    # ================= ETAPA 5 =================
    # Exemplo 5.1: Criação de Processos com Perfil de I/O (Syscalls Agendadas)
    p101 = fs.scheduler.create_process("App_Web", burst_ms=8, priority=1, syscall_spec="read_disk at 3ms (duration: 4ms)", page_seq=[2, 7, 4])
    p102 = fs.scheduler.create_process("App_Render", burst_ms=5, priority=2, syscall_spec="random", page_seq=[0, 1, 2])

    # Mapeia molduras iniciais na RAM Dinâmica para demonstrar Hits, Page Fault e LRU no Exemplo 5.2
    fs.virtual_mem.map_page_direct("App_Web", page_num=2, frame_id=5, timestamp=0)
    fs.virtual_mem.map_page_direct("App_Web", page_num=7, frame_id=12, timestamp=0)
    fs.virtual_mem.fill_remaining_frames(holder_proc="App_Render", holder_pid=102, lru_target_frame=8, lru_age=27)

    # Exemplo 5.2 e 5.3: Execução com Referências a Páginas, LRU, Syscall e Mutex Concorrente
    fs.scheduler.run_steps_with_memory("App_Web", steps=3)
    fs.scheduler.demonstrate_thread_mutex("App_Render")

    # Exemplo 5.4: Escalonamento Combinado (Prioridade + Round-Robin) e Métricas Finais
    p103 = ProcessControlBlock(pid=103, name="App_Auth", burst=4, priority=1)
    p101.syscall_at = 5
    p101.syscall_dur = 1
    fs.scheduler.schedule_priority_rr([p101, p103, p102], quantum=2)