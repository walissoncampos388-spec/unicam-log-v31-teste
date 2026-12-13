# Etapas 3A e 3B | Continuidade de cotações em homologação

> Atualização 3C.1. Para migrações e acesso, siga [ETAPA-3C1.md](ETAPA-3C1.md). Os arquivos em proposed foram promovidos e os procedimentos SQL antigos estão obsoletos.

## Diagnóstico e escopo

No commit e1cec722, dois AppTests consecutivos do mesmo usuário simulado mostraram 2 calças e uma mensagem na primeira sessão, zero calças e nenhuma mensagem na segunda. O cookie recupera uma referência ao cliente autenticado em memória. Os widgets não recuperam os valores de uma sessão anterior. Mudar de tela também remove widgets inativos.

A referência desta etapa é v4.0-dev. O modo de rascunhos fica desligado sem UNICAM_DRAFT_DIR. Use apenas homologação com dados sintéticos. O caminho deve ser absoluto, privativo (0700), externo ao projeto, em disco local persistente do servidor de teste. UNICAM_DRAFT_LIMIT define um inteiro positivo por usuário (padrão 5). Não use pasta compartilhada por outros usuários do sistema, disco de produção ou diretório público. O SQLite contém dados em claro, inclusive texto livre e os dados extraídos necessários para reabrir pedidos. Nunca insira credenciais ou documentos reais. Descarte a massa sintética ao fim da homologação. Exclusão lógica de registros no SQLite não assegura apagamento físico de páginas antigas.

Os testes definem o diretório temporário automaticamente. O modo local controla só rascunhos. Ele não simula sozinho os serviços da aplicação. Não inicie o servidor real para testar. Siga o isolamento de docs/ETAPA-2.md, sem segredos ou plugins externos. Na raiz desta máquina execute:

```sh
TESSDATA_PREFIX=/workspace/unicam-ocr PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /workspace/unicam-312/bin/python -B -m pytest -q -p no:cacheprovider --tb=short tests
```

## Fluxo demonstrativo

1. Preencha a cotação ou importe pedidos. A cada execução concluída com mudanças, aparece “Salvando alterações…” e depois “Rascunho salvo automaticamente” com data e hora UTC. A versão recém-gravada aparece na lista na próxima execução.
2. Na próxima sessão, após autenticação, abra o menu lateral e escolha a versão por horário e código curto. “Continuar cotação” recupera pedido ou cotação. “Iniciar nova cotação” preserva as anteriores. “Descartar rascunho” exige “Confirmar descarte” e oferece “Cancelar”.
3. Em caso de falha mantenha a sessão aberta e tente novamente. Em conflito, salve como cópia se houver espaço, ou reabra a versão atual para substituir a edição local.
4. Após cinco minutos ou mudança dos dados, a prévia anterior exige recálculo. O prazo é provisório para homologação, verificado ao reexecutar a interface. A prévia continua visível. A ação de recalcular conserva o texto manual anterior para conferência. Confira também os caches existentes de cada serviço.

## Persistência e limites

- A identidade vem do perfil após require_login. Campos de cotação e pedido são selecionados explicitamente. O registro inclui etapa, dados extraídos, quantidades a enviar, ajustes, resumo, opções comerciais e seleção, mensagem e horário da tarifa. PDFs binários, cliente Supabase e cookie ficam fora do banco de rascunhos. Não se criou armazenamento persistente no navegador.
- A chave é composta por usuário e identificador aleatório. Escritas são transacionais com revisão esperada. Uma versão excluída não pode ser recriada por uma atualização antiga. Dispositivos precisam usar a mesma instância e o mesmo arquivo. Não há sincronização entre servidores independentes.
- O histórico continua dependendo do botão próprio e da integração original. Rascunhos não escrevem em historico e não são eliminados automaticamente ao finalizar. A eventual política de arquivamento deve ser aprovada.
- Só são recuperáveis valores recebidos pelo servidor e gravados com sucesso. Texto ainda no teclado, sessão interrompida durante a gravação ou falha de disco podem causar perda. Não há fila offline. O filtro de rede está no processo de testes, não no servidor da aplicação.
- AppTest representa novas sessões e reexecuções. O teste de reinício usa um novo processo Python sobre o mesmo SQLite. Não equivale a homologação de navegador, WhatsApp, suspensão de celular, queda de rede real, reinício de infraestrutura ou renovação de sessão Supabase.

## Etapa 3C | Somente após aprovação

1. Criar projeto Supabase vazio e independente, sem credenciais, clientes, webhooks, funções ou agendamentos de produção. Validar schema de profiles, tipos de id, cargos, ativo, políticas de leitura e impossibilidade de autopromoção.
2. Revisar supabase/proposed/003_quote_drafts.sql fora de migrações automáticas. Não executado nesta etapa. Validar permissões herdadas, função de descarte com privilégios elevados, limite por vendedor, tamanho de payload, retenção, criptografia e backup. Ensaiar restauração segregada antes de aplicar no laboratório.
3. Implementar adaptador autenticado no lugar do LocalStore. Inserir somente payload. Atualizar com id e revisão anterior, enviando revisão anterior + 1. Exigir uma linha afetada, tratar zero como conflito. Excluir pela RPC com id e revisão. Não usar uma chave privilegiada para usuários. Manter a origem do usuário exclusivamente no Auth.
4. Testar com dois vendedores, logística, administrador, financeiro, usuário inativo e anônimo. Conferir isolamento inclusive entre administradores, restrições a leitura e escrita direta, RPC, tentativas simultâneas, limite e expiração. Testar reconexão real, duas abas e dispositivos, mudança para WhatsApp, retomada móvel e logout em ambiente sem acesso à produção.
5. Comparar as tarifas com a referência, ensaiar rollback e registrar aprovação. Para desligar o piloto, retirar a configuração local e reiniciar o laboratório após preservar os dados de teste necessários. Nenhuma implantação está autorizada.

## Roadmap pendente — sem implementação

- Disponibilidade preliminar de transporte após o CEP, distinguindo-a da cotação confirmada.
- Texto editável e copiável para solicitar cotação externa após importação do pedido.
- Centralização de pesos e valores estimados após decisão comercial, mantendo até lá as divergências registradas.
- Integrações com J&T, Correios, Braspress, Azul Cargo e Jadlog.
- Logística reversa e preenchimento automático da minuta Azul.
- Importação segura de NF-e e recuperação do XML fiscal original autorizado.
- PEND-SUPABASE-001 continua aberta. Obter revisão autorizada da Edge Function atualizar-rastreios V2 e dos agendamentos, sem alterá-los.

## Registro de execução

Em 13/12/2026, no Python 3.12.14, 40 casos aprovados em 17,33 s, com 25 casos anteriores e 15 novos. Nenhum caso coletado falhou ou foi pulado. Inclui recuperação de duas importações PDF, edição manual, medidas, volumes, concorrência com cópia, falha de gravação e retomada sem consultas. A validação de infraestrutura e navegador descrita na Etapa 3C permanece pendente.
