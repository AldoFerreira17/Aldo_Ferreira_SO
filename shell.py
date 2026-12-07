import getpass
import shlex

from filesystem import FileSystem

AJUDA = """
COMANDOS DISPONÍVEIS

[Sistema de arquivos]
  pwd                              mostra o diretório atual
  cd <caminho>                     muda de diretório (aceita . e ..)
  ls [caminho]                     lista conteúdo com dono, grupo e permissões
  mkdir <caminho>                  cria diretório
  create <caminho> <tam>           cria arquivo (ex: create /a.txt 6KB)
  read <caminho>                   lê arquivo
  write <caminho> "<texto>"        acrescenta texto e executa o SSTF
  tree                             árvore do sistema de arquivos
  status                           mapa de blocos e fragmentação
  raid5 <caminho> <tam>            demonstra RAID 5 (falha + reconstrução)

[Segurança]
  login <usuario> [senha]          troca de usuário; sem senha, ela é pedida sem eco
  logout                           encerra a sessão e volta à tela de login
  passwd                           troca a senha do usuário atual
  whoami                           usuário, grupo e modo atuais
  chmod <caminho> <dono> <grupo> <perm>   ex: chmod /a.txt carlos devs 700 (só root)
  encrypt <caminho> <chave>        criptografa o arquivo (XOR)
  scan                             varredura antivírus de integridade
  corrupt <caminho>                simula adulteração direta no bloco (para testar o scan)

[Memória reservada (contígua)]
  critical <nome> <tam>            aloca processo crítico (ex: critical Drv 512KB)
  kill <nome>                      encerra processo crítico
  rmem                             mapa + diagnóstico de fragmentação externa
  compact                          compactação

[Memória virtual (paginação)]
  frames                           molduras ocupadas da RAM dinâmica
  pt <processo>                    tabela de páginas do processo
  translate <processo> <pag>       tradução página -> moldura (HIT/PAGE FAULT)
  access <processo> <pag> [t]      acessa página (carrega e aplica LRU se preciso)
  fill [processo] [pid]            ocupa todas as molduras livres (para forçar LRU)

[Processos e escalonador]
  proc <nome> <burst> <prio> [syscall]   cria processo
        ex: proc Web 8 1 "read_disk at 3ms (duration: 4ms)"
  run <processo> <passos>          executa passos acessando páginas
  mutex <processo>                 demonstra Mutex entre T1 e T2
  sched <p1> <p2> ... [-q N]       Priority + Round-Robin (quantum padrão 2)
  ps                               lista processos

  help                             esta ajuda
  exit                             sair
"""


class Shell:
    def __init__(self):
        self.fs = FileSystem(block_size=4096, total_blocks=16)
        self.encerrar_sessao = False

    def autenticar(self, tentativas=3):
        """Nenhum comando roda antes de um login válido, nem como root."""
        for i in range(tentativas):
            try:
                user = input("login: ").strip()
                senha = getpass.getpass("Senha: ")
            except (EOFError, KeyboardInterrupt):
                print()
                return False
            if user in self.fs.users and self.fs.users[user]["hash"] == self.fs._hash_pw(senha):
                self.fs.login(user, senha)
                return True
            print(f"Login incorreto. Tentativa {i + 1} de {tentativas}.\n")
        print("Número máximo de tentativas excedido. Acesso bloqueado.")
        return False

    # ---------- utilidades ----------
    def prompt(self):
        sufixo = "#" if self.fs.mode == "MODO_KERNEL" else "$"
        return f"{self.fs.user}@so:{self.fs._abs_path(self.fs.cwd)}{sufixo} "

    def node(self, path):
        if path == ".":
            return self.fs.cwd
        return self.fs._resolve(path)[2]

    def proc(self, nome):
        p = self.fs.scheduler.processes.get(nome)
        if not p:
            print(f"Erro: processo '{nome}' não existe (use 'ps').")
        return p

    # ---------- comandos: arquivos ----------
    def cmd_pwd(self):
        print(self.fs._abs_path(self.fs.cwd))

    def cmd_cd(self, path="/"):
        n = self.node(path)
        if not n or not n.is_dir:
            return print(f"cd: '{path}' não é um diretório válido.")
        if self.fs._check_acl(n, path, 'x'):
            self.fs.cwd = n

    def cmd_ls(self, path="."):
        n = self.node(path)
        if not n:
            return print(f"ls: '{path}' não encontrado.")
        if not n.is_dir:
            return print(f"{n.perms} {n.owner:<8} {n.group:<8} {n.size:>7} {n.name}")
        if not self.fs._check_acl(n, path, 'r'):
            return
        for c in n.children.values():
            nome = c.name + ("/" if c.is_dir else "")
            cripto = " [criptografado]" if c.encrypted else ""
            print(f"{c.perms} {c.owner:<8} {c.group:<8} {c.size:>7} {nome}{cripto}")
        if not n.children:
            print("(vazio)")

    def cmd_mkdir(self, path):
        self.fs.mkdir(path)

    def cmd_create(self, path, size):
        self.fs.create(path, size)

    def cmd_read(self, path):
        self.fs.read_file(path)

    def cmd_write(self, path, text):
        self.fs.write_file(path, text)

    def cmd_tree(self):
        self.fs.print_tree()

    def cmd_status(self):
        self.fs.fs_status()

    def cmd_raid5(self, path, size):
        self.fs.write_raid5(path, size)

    # ---------- comandos: segurança ----------
    def cmd_login(self, user, password=None):
        if password is None:
            password = getpass.getpass("Senha: ")
        ok = user in self.fs.users and self.fs.users[user]["hash"] == self.fs._hash_pw(password)
        if not ok:
            print(f"> login --user {user}\nSenha: {'*' * len(password)}")
            return print("Falha na autenticação: usuário ou senha inválidos. Sessão mantida.\n")
        self.fs.login(user, password)

    def cmd_logout(self):
        self.encerrar_sessao = True

    def cmd_passwd(self):
        atual = getpass.getpass("Senha atual: ")
        u = self.fs.users[self.fs.user]
        if u["hash"] != self.fs._hash_pw(atual):
            return print("passwd: senha atual incorreta.")
        nova = getpass.getpass("Nova senha: ")
        if len(nova) < 4 or nova != getpass.getpass("Repita a nova senha: "):
            return print("passwd: senhas diferentes ou curtas demais (mínimo 4). Nada foi alterado.")
        u["hash"] = self.fs._hash_pw(nova)
        print(f"Senha de '{self.fs.user}' alterada.")

    def cmd_whoami(self):
        print(f"Usuário: {self.fs.user} | Grupo: {self.fs.group} | Modo: {self.fs.mode}")

    def cmd_chmod(self, path, owner, group, perms):
        if self.fs.mode != "MODO_KERNEL":
            return print("chmod: negado, apenas root (MODO_KERNEL) altera ACL.")
        if not self.node(path):
            return print(f"chmod: '{path}' não encontrado.")
        if len(perms) != 3 or not perms.isdigit() or any(c in "89" for c in perms):
            return print("chmod: permissão deve ter 3 dígitos octais (ex: 750).")
        self.fs.set_acl(path, owner, group, perms)
        print(f"ACL de '{path}' atualizada: {owner}:{group} {perms}")

    def cmd_encrypt(self, path, key):
        n = self.node(path)
        if not n or n.is_dir:
            return print(f"encrypt: '{path}' não é um arquivo.")
        self.fs.encrypt_file(path, key)

    def cmd_scan(self):
        self.fs.antivirus_scan()

    def cmd_corrupt(self, path):
        n = self.node(path)
        if not n or n.is_dir:
            return print(f"corrupt: '{path}' não é um arquivo.")
        bloco = self.fs.disk[self.fs.disk[n.inode_block].pointers[0]]
        bloco.data[:15] = b"DADO_CORROMPIDO"
        print(f"Bloco {bloco.index} de '{path}' adulterado direto no disco (hash não atualizado).")

    # ---------- comandos: memória reservada ----------
    def cmd_critical(self, name, size):
        self.fs.create_critical_process(name, size)

    def cmd_kill(self, name):
        self.fs.terminate_critical_process(name)

    def cmd_rmem(self):
        self.fs.reserved_mem.status()

    def cmd_compact(self):
        self.fs.reserved_mem.compact()

    # ---------- comandos: paginação ----------
    def cmd_frames(self):
        vm = self.fs.virtual_mem
        print(f"Molduras ocupadas: {len(vm.frames)}/{vm.total_frames}")
        for f in sorted(vm.frames):
            d = vm.frames[f]
            print(f"  Moldura {f:03d}: {d['proc']} (PID {d['pid']}) pág {d['page']} | último acesso t={d['last_used']}")
        if not vm.frames:
            print("  (RAM dinâmica vazia)")

    def cmd_pt(self, name):
        pt = self.fs.virtual_mem.page_tables.get(name)
        if not pt:
            return print(f"Erro: '{name}' não tem tabela de páginas.")
        print(f"Tabela de páginas de {name} (PID {pt['pid']}):")
        for pg, fr in pt["pages"].items():
            print(f"  Página {pg:02d} -> " + (f"Moldura {fr}" if fr is not None else "[não mapeada]"))

    def cmd_translate(self, name, page):
        if name not in self.fs.virtual_mem.page_tables:
            return print(f"Erro: '{name}' não tem tabela de páginas.")
        self.fs.virtual_mem.translate_address(name, int(page))

    def cmd_access(self, name, page, t=None):
        vm = self.fs.virtual_mem
        if name not in vm.page_tables:
            return print(f"Erro: '{name}' não tem tabela de páginas.")
        page = int(page)
        if page not in vm.page_tables[name]["pages"]:
            return print(f"Erro: página {page} fora do espaço de endereçamento de '{name}'.")
        vm.clock = int(t) if t else vm.clock + 1
        r = vm.access_page_step(name, page, vm.clock)
        print(f"[t={vm.clock}] Página {page} de {name}: {r['status']} -> Moldura {r['frame']}")
        if r.get("victim"):
            v = r["victim"]
            print(f"  LRU: removida pág {v['page']} de {v['proc']} (PID {v['pid']}), ociosa há {v['idle']}ms, enviada ao swap.")

    def cmd_fill(self, name="Ocupante", pid="200"):
        self.fs.virtual_mem.fill_remaining_frames(holder_proc=name, holder_pid=int(pid))
        print(f"Molduras livres ocupadas por '{name}' (PID {pid}). A moldura 8 é a mais antiga (vítima LRU).")

    # ---------- comandos: processos ----------
    def cmd_proc(self, name, burst, prio, syscall=None):
        self.fs.scheduler.create_process(name, int(burst), int(prio), syscall_spec=syscall)

    def cmd_run(self, name, steps):
        if self.proc(name):
            self.fs.scheduler.run_steps_with_memory(name, int(steps))

    def cmd_mutex(self, name):
        if self.proc(name):
            self.fs.scheduler.demonstrate_thread_mutex(name)

    def cmd_sched(self, *args):
        args = list(args)
        quantum = 2
        if "-q" in args:
            i = args.index("-q")
            quantum = int(args[i + 1])
            del args[i:i + 2]
        procs = [self.proc(n) for n in args]
        if not procs or None in procs:
            return print("Uso: sched <p1> <p2> ... [-q N]")
        self.fs.scheduler.schedule_priority_rr(procs, quantum=quantum)

    def cmd_ps(self):
        ps = self.fs.scheduler.processes
        if not ps:
            return print("Nenhum processo criado.")
        for p in ps.values():
            print(f"PID {p.pid} | {p.name:<12} | burst {p.burst}ms | prio {p.priority} | {p.state}")

    def cmd_help(self):
        print(AJUDA)

    # ---------- laço principal ----------
    def executar(self, linha):
        try:
            partes = shlex.split(linha)
        except ValueError as e:
            return print(f"Erro de sintaxe: {e}")
        if not partes:
            return True
        cmd, args = partes[0], partes[1:]
        if cmd in ("exit", "quit", "sair"):
            return False
        func = getattr(self, f"cmd_{cmd}", None)
        if not func:
            print(f"Comando desconhecido: '{cmd}'. Digite 'help'.")
            return True
        try:
            func(*args)
        except TypeError:
            print(f"Argumentos inválidos para '{cmd}'. Digite 'help'.")
        except (ValueError, KeyError, IndexError, AttributeError) as e:
            print(f"Erro ao executar '{cmd}': {e!r}")
        return True

    def loop(self):
        print("Simulador de SO - Aldo Ferreira (UFRPE). Acesso restrito: faça login.\n")
        while self.autenticar():
            self.encerrar_sessao = False
            print("Digite 'help' para ver os comandos.\n")
            while not self.encerrar_sessao:
                try:
                    linha = input(self.prompt())
                except (EOFError, KeyboardInterrupt):
                    print()
                    print("Encerrando simulador.")
                    return
                if self.executar(linha) is False:
                    print("Encerrando simulador.")
                    return
            print("Sessão encerrada.\n")
        print("Encerrando simulador.")


if __name__ == "__main__":
    Shell().loop()