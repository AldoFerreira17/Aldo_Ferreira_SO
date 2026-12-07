from collections import deque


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
