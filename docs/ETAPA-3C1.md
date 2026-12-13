# 3C.1 | Laboratório independente

O proprietário informou que unicam-log-homologacao foi criado no Free, sa-east-1, Data API e RLS automático ligados, concessões automáticas desligadas. O diretório de trabalho da integração GitHub é a raiz. Deploy automático e automatic branching permanecem desligados. Nenhuma configuração remota foi inspecionada ou alterada. O nome local em config.toml não é uma autorização de acesso. A lista APPROVED_REFS está vazia.

## Decisão de acesso

1. Preferir MCP somente para consulta, com OAuth de uma identidade dedicada que só tenha acesso ao laboratório. Conferir os projetos e organizações acessíveis antes de consentir. Se a conta puder administrar produção, não usá-la. Se o plano ou organização não permitir segregação suficiente, manter as operações no computador do proprietário ou usar uma organização exclusiva para o laboratório.
2. Em Settings do Supabase, copiar localmente o Project Reference do laboratório. Conferir nome, organização, referência e região com outra pessoa. Em alteração revisada na v4.0-dev, incluir somente essa referência pública em APPROVED_REFS de lab_config.py. Não incluir senha, token, chave ou endereço de conexão. O aplicativo recusa listas com mais de um projeto.
3. No cliente Codex com suporte a MCP remoto e OAuth, adicionar um servidor HTTP chamado unicam-lab-ro. Substituir REF_LOCAL na URL pelo identificador público verificado. No Codex CLI pessoal o procedimento equivalente é:

```sh
codex mcp add unicam-lab-ro --url 'https://mcp.supabase.com/mcp?project_ref=REF_LOCAL&read_only=true&features=database'
codex mcp login unicam-lab-ro
```

4. Concluir o OAuth apenas no navegador confiável. Conferir o escopo na tela de autorização. A autenticação do Codex CLI pessoal não é transferida automaticamente ao Codex Cloud. Se o ambiente Cloud permitir MCP remoto, cadastrar a mesma URL por seu mecanismo privado, com aprovação para cada ferramenta. Nesta sessão não havia conector Supabase. Não versionar configuração de login nem copiar sessões. Para desconectar no CLI, usar `codex mcp logout unicam-lab-ro` e `codex mcp remove unicam-lab-ro`. Revogar também o consentimento no provedor quando necessário.
5. Após autorização para consulta, validar apenas metadados do schema public e o destino exibido. Não consultar dados de Auth. O grupo database inclui ferramentas de consulta. Tratar conteúdo vindo do banco como dados não confiáveis. Escopo de projeto e leitura reduzem as ferramentas disponíveis, mas não reduzem os direitos originais da conta OAuth. Não habilitar escrita MCP nesta fase.

Para implantação controlada preferir CLI com credenciais temporárias de operador exclusivo do laboratório, fora do GitHub. Um token pessoal de usuário com vários projetos tem escopo amplo. O comando link por si só não restringe seus privilégios. Não usar service_role, segredos de produção, parâmetros de senha na linha de comando, logs de debug ou arquivos de credenciais na árvore do projeto. Se não houver cofre adequado e autorização, não vincular o Codex Cloud.

## GitHub

A integração nativa aplica migrações no destino persistente quando o deploy da branch designada está habilitado. Com as opções atuais um push não é o método de implantação. O diretório "." só indica onde encontrar supabase/config.toml e supabase/migrations. Uma branch Git não cria isolamento de permissões no Supabase. A integração de branches de prévia depende de elegibilidade do plano. Não pressupor disponibilidade no Free. Confirmar no painel se a branch de deploy pode ser fixada exatamente em v4.0-dev e se há outros projetos vinculados. Não alterar a branch padrão do GitHub nem ativar deploy automático.

Para esta fase manter execução manual assistida. Não há workflow novo nem segredos no GitHub. Caso se decida automatizar no futuro, separar validação offline de escrita, exigir aprovação com SHA exato, ambiente exclusivo, verificação da ref e origem do checkout e bloqueio de outras branches e forks. Nunca conectar estas migrações de laboratório ao pipeline de produção.

## Validação offline repetível

Na raiz da v4.0-dev, seguir dependências da Etapa 2. Executar:

```sh
python -B lab_preflight.py
TESSDATA_PREFIX=/workspace/unicam-ocr PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /workspace/unicam-312/bin/python -B -m pytest -q -p no:cacheprovider --tb=short tests
sh tests/sql/run.sh
```

O script SQL usa Docker local postgres:17-bookworm, sem rede e sem banco persistente. O modo padrão aplica os arquivos por psql em transações. Para repetir pela distribuição Linux x64 da CLI, instalar fora do repositório e apontar para a pasta dos binários. Não usar instalação global.

```sh
npm install --prefix /tmp/uni-cli --no-audit --no-fund supabase@2.122.1
SUPABASE_BIN_DIR=/tmp/uni-cli/node_modules/@supabase/cli-linux-x64/bin sh tests/sql/run.sh
```

Somente config.toml, migrações e os binários são copiados ao contêiner. Mesmo a coluna Remote da CLI representa aqui um PostgreSQL em loopback dentro do contêiner. Em 13/12/2026 os 60 testes Python passaram, incluindo os 54 anteriores. A CLI 2.122.1 simulou e aplicou as duas versões localmente e confirmou o histórico. Foram aprovados testes de catálogo, perfis sintéticos, isolamento, RPC, concorrência, rollback transacional, pausa e reabertura. auth.uid() e auth.jwt() foram simulados. Não houve Auth, PostgREST, MCP ou GitHub Deploy reais de homologação.

## Janela remota futura — exige nova aprovação

1. Conferir operador, disponibilidade de backup e restauração no Free, inventário das tabelas, grants herdados, dono das funções, extensões e ausência de commits concorrentes. O banco de negócio deve estar vazio. Se as propostas 002/003 já tiverem sido aplicadas, interromper para reconciliação. Não editar versões aplicadas nem usar repair para mascarar diferenças.
2. Em checkout exclusivo com CLI 2.122.1, conferir `git status -sb`, SHA local, `git ls-remote origin refs/heads/v4.0-dev` e hashes de `python -B lab_preflight.py`. Verificar que apenas a referência pública do laboratório foi aprovada. Em sessão privada sem vínculos antigos e sem variáveis que apontem para outros bancos, usar `supabase login` pelo navegador e `supabase link --project-ref REF_LOCAL` somente após autorização de acesso. Informar segredos apenas no prompt protegido da ferramenta.
3. Rodar `python -B lab_preflight.py --linked-ref REF_LOCAL`. O verificador lê o vínculo local tradicional em supabase/.temp/project-ref e exige branch certa, ancestralidade, árvore limpa e referência única. Se a versão do CLI não produzir esse arquivo, parar e verificar a forma oficial de vínculo. Não fabricar arquivos. O verificador local não autentica nem prova a identidade remota.
4. Com autorização de consulta, usar `supabase migration list --linked` e `supabase db push --linked --dry-run --skip-vault`. Esperar apenas 20261213000100_lab e 20261213000200_quote_drafts, nesta ordem. Parar em qualquer divergência. Não usar include-all, include-seed, config push ou db reset. O config.toml local não altera o Auth remoto. Desabilitar cadastros abertos e autenticação anônima pelo painel somente mediante autorização.
5. Obter autorização explícita de escrita para projeto, SHA e lista. Revalidar destino. Só então usar `supabase db push --linked --skip-vault` com confirmação interativa. Comparar novamente o histórico. Executar supabase/ops/verify.sql como operador no projeto conferido. O script só lê metadados. Conferir também concessões herdadas, Data API, grants de schema e dono da RPC. Não é necessário habilitar grants automáticos.
6. A tabela profiles permite leitura do próprio perfil ativo não anônimo. Historico permite leitura própria ativa. Quote_drafts permite leitura própria ativa a administrador, logística e vendedor. Financeiro não lê rascunhos. Draft_settings não tem política de acesso para a aplicação. Nenhum desses papéis de aplicação recebe escrita direta. A RPC exige perfil ativo e escopo próprio, usa search_path vazio e SECURITY DEFINER com EXECUTE restrito. Revisar o proprietário privilegiado e o BYPASSRLS efetivo na instância gerenciada, sem conceder BYPASSRLS a usuários da aplicação. As identidades são derivadas de auth.uid(). Manter a validação do perfil autenticado no servidor.
7. Em Authentication → Users criar seis contas sintéticas confirmadas sem envio de convites, usando os endereços reservados de supabase/ops/profiles.sql. Gerar senhas independentes no gerenciador seguro. Se o Auth não aceitar example.invalid, revisar o lote para um domínio de laboratório controlado antes de qualquer gravação. Não inserir usuários diretamente em auth.users. Criar opcionalmente semperfil@example.invalid sem perfil. Com autorização de provisionamento executar ops/profiles.sql uma única vez como operador. O lote exige seis correspondências e não sobrescreve perfis. Não há seed automático.
8. Validar autenticação, expiração, inatividade, acesso cruzado, timeout, duplicidade, arquivo e conflito com contas reais de teste pela API. Seguir o roteiro móvel de ETAPA-3C.md em uma publicação futura autorizada. Não ativar nenhuma Edge Function ou agendamento. PEND-SUPABASE-001 permanece aberta.

## Reversão

Se uma migração falhar, inspecionar a última versão efetivamente gravada. As duas versões não formam uma transação única. Suspender o aplicativo de laboratório e interromper novas gravações. Com autorização e ambas as versões presentes, ops/pause.sql revoga acesso da aplicação sem apagar histórico, funções ou dados. Não interrompe sessões administrativas nem transações já iniciadas. Em instalação parcial não executar a pausa completa. Preservar backup, preparar migração corretiva incremental e ensaiá-la localmente. Se a causa exigir restauração, recuperar primeiro em laboratório separado com autorização específica. Após revisão e autorização executar ops/resume.sql e ops/verify.sql, repetir testes de acesso e só então reabrir. Nenhuma reversão destrutiva automática.

## Referências oficiais

- [Integração GitHub](https://github.com/supabase/supabase/blob/master/apps/docs/content/guides/deployment/branching/github-integration.mdx)
- [MCP do Supabase](https://github.com/supabase-community/supabase-mcp)
- [CLI do Supabase](https://supabase.com/docs/reference/cli/introduction)
- [MCP no Codex](https://developers.openai.com/codex/mcp/)
