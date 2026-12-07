from filesystem import FileSystem
from process import ProcessControlBlock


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
