from collections import deque

from process import Mutex, ProcessControlBlock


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
