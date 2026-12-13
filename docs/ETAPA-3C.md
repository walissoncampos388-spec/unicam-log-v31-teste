# 3C | Preparação do laboratório independente

> Atualização 3C.1. Para migrações e acesso, siga [ETAPA-3C1.md](ETAPA-3C1.md). Os arquivos em proposed foram promovidos e os procedimentos SQL antigos estão obsoletos.

Este procedimento é para uma futura janela autorizada. Nenhum recurso remoto foi criado ou alterado nesta etapa, exceto a publicação do código em v4.0-dev. Não aplique os arquivos em produção nem sobre as propostas antigas. Os scripts foram preparados para um projeto vazio.

## O que foi validado

- Python 3.12.14, 54 casos aprovados em 20,06 s. Os 40 casos de referência continuam no conjunto. O cliente PostgREST foi simulado, inclusive no teste de interface. SQLite serve somente a testes com dados sintéticos.
- PostgreSQL 17 local em Docker sem rede e sem volume do host. O script tests/sql/run.sh cria um banco descartável e simula o schema auth e a identidade de cada conta. Foram executados 002 e 003, incluindo leitura de terceiros, DML direto, RPC de terceiros, perfis inativos, financeiro, vendedor, administrador, logística, acesso anônimo, limite, revisão obsoleta, tarifa vencida, falha de inserção no histórico com rollback, arquivamento atômico e concorrência entre duas conexões. Uma atualização venceu e a outra recebeu conflito.
- Não foram validados Auth real, emissão e expiração de JWT, PostgREST real, permissões herdadas do projeto gerenciado, publicação, suspensão móvel ou recuperação entre dispositivos reais.
- Para repetir, siga a Etapa 2 para dependências e OCR. Na raiz, em máquina limpa sem credenciais:

```sh
TESSDATA_PREFIX=/workspace/unicam-ocr PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /workspace/unicam-312/bin/python -B -m pytest -q -p no:cacheprovider --tb=short tests
sh tests/sql/run.sh
```

O segundo comando requer Docker local e a imagem postgres:17-alpine. Não recebe uma conexão externa. O filtro seccomp da suíte Python foi mantido.

## Procedimento do proprietário para o Supabase

1. Depois da autorização da infraestrutura, no painel Supabase selecione a organização apropriada, New project e o nome exato **unicam-log-homologacao**. Escolha região, plano e política de backup adequados. Guarde a senha do banco no gerenciador de segredos da empresa. Não restaure dados de produção. Não conecte webhooks, replicação, transportadoras ou agendamentos.
2. Em Project Settings confira o nome, a organização, a região e o Project ID (ref). Compare localmente com o projeto de produção. Devem ser diferentes. A referência é um identificador público. Um segundo responsável deve confirmar a correspondência antes de autorizar a inclusão de apenas esse ref em APPROVED_REFS em lab_config.py, via revisão na v4.0-dev. A lista entregue está vazia. Não aprove o ref com base apenas no nome do app.
3. Revise com o administrador os schemas, papéis, grants padrão e permissões de criação de funções. O laboratório deve ter as estruturas nativas do Supabase Auth, sem tabelas de negócio existentes. Não instale a simulação presente em tests/sql. Não use chaves privilegiadas no aplicativo.
4. Após autorização específica de migração, confirme novamente o projeto no SQL Editor. Revise e execute separadamente supabase/proposed/002_lab.sql e depois 003_quote_drafts.sql. Interrompa em caso de erro. A primeira proposta cria apenas profiles e historico mínimos. A segunda cria a tabela, os parâmetros, as políticas e a RPC. Não reaplicar sobre tabelas existentes. Conferir schema public disponível à Data API, RLS, privilégios efetivos e ausência de rotas de escrita adicionais.
5. Em Authentication, restrinja inscrições públicas e use contas controladas de teste sem dados reais. Crie dois vendedores diferentes, um perfil de logística, um administrador, um financeiro e um inativo. Não envie convites a clientes. Em Table Editor → profiles cadastre cada UUID do Auth como id, nome fictício, cargo em minúsculas (vendedor, logistica, administrador ou financeiro) e ativo. O padrão é inativo. Valide ainda uma conta sem perfil.
6. Confira em Settings → API Keys a disponibilidade de uma chave publicável do próprio laboratório. Guarde-a somente nas configurações privadas da aplicação. Não copie chaves administrativas, URLs de produção nem valores para Git, documentação ou chat.
7. A identidade vem de Auth.get_user no servidor e de auth.uid() no banco. Os usuários têm SELECT próprio sob RLS. A RPC de escrita com search_path vazio revalida perfil ativo e proprietário. Nenhum vendedor pode informar owner_id ou modificar o perfil via API. O administrador da aplicação não tem acesso especial aos rascunhos. A função com SECURITY DEFINER deve permanecer sob controle do responsável pelo banco. Revisar EXECUTE herdado e dono da função. Validar que nenhum papel anônimo pode executá-la.
8. Verifique com identidades de teste a lista, inclusão, edição, descarte, confirmação, arquivamento e rejeição de acesso entre contas. Verifique que perfis bloqueados ou sem cadastro não entram. Acesso financeiro a rascunhos deve ser negado. Não conceda privilégios adicionais para contornar erros. Inspecione o retorno escalar JSON da RPC e o comportamento de respostas vazias e de falhas. O painel de rastreamento não integra este banco mínimo.
9. Documente separadamente backup, retenção, restauração e limpeza da massa sintética. Em caso de divergência, retire o piloto do ar e preserve o laboratório para diagnóstico. Não restaure nem altere produção.

## Aplicativo Streamlit privado futuro

1. Após autorização, use Create app no Streamlit Community Cloud com o repositório walissoncampos388-spec/unicam-log-v31-teste, branch v4.0-dev, arquivo **homologacao.py**, Python 3.12 e URL exclusiva. Nunca reutilize o app existente. Escolha acesso privado, restrinja membros e confirme o SHA que será implantado. Mudanças futuras na branch podem gerar redeploy automático.
2. Em Advanced settings → Secrets configure na raiz UNICAM_ENV com o texto homologacao. Configure os parâmetros abaixo como strings antes da seção homologacao. Nessa seção privada informe project_ref e publishable_key do laboratório. O endereço é construído pelo código a partir da referência aprovada. Não defina UNICAM_DRAFT_DIR, SUPABASE_URL, SUPABASE_KEY ou segredos de transportadoras. A entrada dedicada interrompe a abertura se faltar a configuração ou se a referência não estiver autorizada. Nunca use app.py como entrada deste piloto.
3. Verifique dependências, OCR em português, versão do Python e modo privado. Use somente PDFs sintéticos e dados de destino fictícios. Nesta entrada, rastreamento, rota pública e cotações online ficam bloqueados. A cotação usa a tabela fixa do projeto. O compartilhamento da cotação é simulado. Não acione links externos de outros fluxos, inclusive solicitação de NF. Não disponibilize o aplicativo publicamente.
4. Faça primeiro um teste negativo com referência ausente. Deve surgir o bloqueio de configuração. Só depois configure o ref autorizado. Confira a faixa de homologação e o histórico próprio. Registre falhas sem incluir dados pessoais, payloads ou credenciais. O desligamento consiste em suspender somente o app de laboratório e revogar acessos de teste.

## Parâmetros propostos

| Configuração | Padrão | Observação |
|---|---|---|
| UNICAM_DRAFT_LIMIT | 10 | 1 a 10. Alinhar com draft_settings.max_active |
| UNICAM_QUOTE_MINUTES | 30 | Alinhar com draft_settings.ttl_seconds em segundos |
| UNICAM_CARRIER_MINUTES | {} | Texto JSON de nome de transportadora e minutos. Usar somente prazos confirmados |
| UNICAM_RETENTION_DAYS | 7 | Sinalizar revisão de inatividade, sem apagar nem arquivar silenciosamente |
| UNICAM_AUTO_ARCHIVE | 1 | SQLite. No projeto independente vale draft_settings.auto_archive, inicialmente verdadeiro |

A validade mais curta entre opções retornadas prevalece por segurança. Sem prazo cadastrado vale o padrão. O prazo armazenado não é ampliado ao retomar. Não há leitura automática de contratos. O relógio do banco limita a finalização ao teto configurado, conferindo prazo e mensagem contra o snapshot. O conteúdo comercial enviado pelo cliente autenticado ainda não constitui uma tarifa certificada pela transportadora. Decidir futuramente como verificar ofertas assinadas e eventual desconto da idade dos caches. O armazenamento usa instantes UTC e a interface mostra America/Sao_Paulo. Um rascunho arquivado permanece no banco para auditoria. Não há restauração de arquivo na interface. Definir expurgo, tratamento de backups e consentimento antes de qualquer dado real.

## Roteiro de homologação manual

Para cada caso anotar dispositivo, navegador, versão, horário SP, código curto do rascunho, revisão, resultado e evidência anonimizada. Repetir em iPhone/Safari, iPhone/Chrome, Android/Chrome e computador com Chrome e Safari quando disponível.

| Caso | Execução e resultado esperado |
|---|---|
| Nova sessão | Importar dois PDFs fictícios, editar quantidades, salvar e recarregar. Retomar a mesma revisão com seleções e valores preservados |
| WhatsApp | Editar mensagem, confirmar salvamento, alternar manualmente para o WhatsApp sem enviar, retornar após 1 e 31 minutos. No segundo caso exigir recálculo |
| Suspensão | Bloquear celular, encerrar navegador e reabrir. Após login recuperar apenas dados confirmados |
| Rede | Alternar Wi-Fi e dados móveis, depois modo avião antes e depois da confirmação. Nenhuma gravação sem resposta pode gerar confirmação nova. Conferir revisão antes de repetir |
| Dois aparelhos | Abrir a mesma revisão no celular e computador, editar simultaneamente. Apenas uma escrita vence. Outra aba deve preservar a edição como cópia ou recarregar |
| Segurança | Repetir com outro vendedor, conta inativa e financeiro. Nenhum rascunho do primeiro deve aparecer |
| Validade | Usar validade curta no laboratório, aguardar sem interação e clicar em compartilhar ou finalizar. Exigir recálculo e não gerar histórico |
| Histórico | Confirmar finalização uma vez. Conferir uma linha no histórico e arquivamento somente após commit. Simular timeout e verificar o histórico antes de repetir |
| Retenção | Usar massa sintética antiga. Confirmar aviso e possibilidade de retomar. Chegar ao limite sem perda de registros |
| Operação | Reiniciar o app de teste e reautenticar. Confirmar recuperação no mesmo projeto |

## Alterações não transmitidas e pendências

O Streamlit envia valores ao confirmar campos ou perder foco. Não há garantia de recuperação de digitação anterior à transmissão. Não gravar PII em localStorage, cookies ou URLs. Para avaliação futura, testar componente com debounce, sequência de edição e confirmação por revisão, mantendo apenas memória volátil até o ACK e aviso de alterações pendentes. Uma fila offline durável exigiria análise de chaves, expiração e proteção em dispositivos compartilhados. Não foi implementada.

PEND-SUPABASE-001 permanece aberta. O código da Edge Function atualizar-rastreios V2 e os agendamentos não constam do material auditado. Não copiar, ativar ou alterar automações. Manter também as pendências comerciais da Etapa 3.
