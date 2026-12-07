import math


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
