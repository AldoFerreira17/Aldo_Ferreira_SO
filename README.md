# Simulador de Sistema de Arquivos, Memória e Processos (SO)

**Autor:** Aldo Ferreira  
**Instituição:** Universidade Federal Rural de Pernambuco (UFRPE)  
**Disciplina:** Sistemas Operacionais  

Este projeto implementa um Simulador completo de Sistema Operacional em Python (`main.py`), integrando sistema de arquivos, escalonamento de disco, redundância RAID 5, segurança/ACL, gerenciamento de memória híbrida e escalonamento combinado de processos e threads.

---

## Funcionalidades Implementadas

### Etapa 1: Hierarquia em Árvore, CRUD e Alocação Física (i-node)
* **Navegação:** Suporte a caminhos absolutos e relativos (`.` e `..`).
* **Operações CRUD:** `mkdir`, `create`, `read_file`, `write_file` e `rm` operando sobre blocos físicos (`bytearray(4096)`).
* **Alocação Indexada (i-node):** Tabela de ponteiros em bloco dedicado e cálculo dinâmico de fragmentação interna.

### Etapa 2: Subsistema de E/S, Escalonamento SSTF e RAID 5
* **Escalonamento SSTF:** Ordenação da fila de trilhas pelo menor tempo de busca (*Shortest Seek Time First*).
* **RAID 5 Real:** Particionamento em 3 discos físicos, cálculo matemático de paridade bit a bit (`XOR`), falha física forçada e reconstrução real dos bytes via `XOR` dos discos sobreviventes.

### Etapa 3: Segurança, ACL, Criptografia e Antivírus
* **Modos e Autenticação:** Alternância entre `MODO_KERNEL` (`root`) e `MODO_USUARIO`, com senhas armazenadas em hash `SHA-256` + *Salt*.
* **Controle de Acesso (ACL):** Verificação de permissões octais (`rwx`) para Proprietário, Grupo e Outros.
* **Criptografia e Integridade:** Cifra `XOR` aplicada diretamente sobre os bytes dos blocos físicos e varredura de integridade que recalcula o hash `SHA-256` real de cada bloco para acusar adulterações.

### Etapa 4: Gerenciamento de Memória Híbrida (Contígua + Paginada)
* **Região Estática/Reservada (`ReservedMemory`):** Alocação contígua (*First-Fit*) de 4 MB exclusiva para o Kernel e drivers críticos, com diagnóstico de fragmentação externa e rotina real de **compactação** de endereços base.
* **Região Dinâmica Virtual (`VirtualMemoryManager`):** Gerenciamento por paginação (páginas de 4 KB) para processos comuns, tradução de endereço lógico para moldura física e tratamento de **Page Fault** com swapping real para disco usando **LRU**.

### Etapa 5: Gerenciamento de Processos, Threads/Mutex e Escalonamento Priority + RR
* **Ciclo de Vida e Perfil de I/O (`ProcessControlBlock`):** Gestão explícita de estados (`NOVO -> PRONTO -> EXECUTANDO -> BLOQUEADO -> CONCLUÍDO`) com disparo automático de Syscalls agendadas.
* **Referências à RAM e Concorrência:** Execução ciclo a ciclo atualizando molduras físicas e timestamps LRU, além de controle de exclusão mútua real via `Mutex` entre threads (`T1` e `T2`).
* **Escalonamento Combinado (`CPUScheduler`):** Filas de prioridade com preempção por quantum (*Round-Robin*) no mesmo nível e cálculo automático de **Tempo de Espera (WT)**, **Turnaround Time (TAT)**, **Trocas de Contexto** e **Utilização da CPU**.

---

## Como Executar

```bash
git clone https://github.com/AldoFerreira17/Aldo_Ferreira_SO.git
cd Aldo_Ferreira_SO
python main.py          # demonstração automática das 5 etapas
python shell.py         # terminal interativo (digite 'help')
```

---

## Estrutura do Projeto

| Arquivo | Conteúdo |
|---|---|
| `shell.py` | Terminal interativo: digite comandos (`mkdir`, `login`, `chmod`, `access`, `sched`...) |
| `main.py` | Ponto de entrada: apenas instancia o sistema e executa a demonstração das 5 etapas |
| `filesystem.py` | `FileSystem` (i-node, SSTF, RAID 5, ACL, criptografia, antivírus) |
| `disk_block.py` | `DiskBlock` (bloco físico de 4 KB com hash) |
| `file_node.py` | `FileNode` (nó da árvore de diretórios/arquivos) |
| `reserved_memory.py` | `ReservedMemory` (área contígua First-Fit + compactação) |
| `virtual_memory.py` | `VirtualMemoryManager` (paginação, Page Fault, LRU) |
| `process.py` | `Mutex` e `ProcessControlBlock` |
| `scheduler.py` | `CPUScheduler` (Priority + Round-Robin) |
