# UNICAM LOG V4.0 — referência de homologação

## Controle de versões

Em 13/12/2026 a referência v3.9.4 era `e71c8ef961a0b9ebeffbf845f80fbba73ff7e857`, árvore `6483bb677fdd5f824bb4f21e7272b95a1fedf617`. A branch v4.0-dev nasceu desse commit. A main ainda contém a V3.1 e a antiga v4.0 contém a V3.9.1. Escolha v4.0-dev como referência no Codex em cada tarefa. Confira AGENTS.md antes de editar. O procedimento de inicialização antigo, baseado em main, é inadequado para estes testes.

Para conferir os arquivos adicionados, execute na raiz:

```sh
git status -sb
git diff --name-status e71c8ef961a0b9ebeffbf845f80fbba73ff7e857 HEAD
```

## Arquitetura e limites de confiança

O Streamlit reexecuta app.py a cada interação. O módulo controla navegação, pesos, medidas, tarifas da Plan1, OpenCEP, Frenet, comparação e texto comercial. database.py usa Auth do Supabase, profiles, historico e rastreamentos. O cookie em session_cookie/index.html referencia um cliente autenticado em memória por até 12 horas. Uma reconexão pode recuperar identidade sem recuperar os widgets. O histórico depende do salvamento manual.

modules_ui.py integra a importação e separação de pedidos, solicitação de NF, embalagem e etiquetas. logistics.py interpreta PDF e XML e distribui peças. A interface utiliza label_design.py para o PDF de etiquetas. responsive_ui.py trata tabelas. correios_api.py calcula preço e prazo. correios_rastreio.py interpreta eventos em lotes de 50. tracking.py fornece portais e código complementar. rastreamento_ui.py usa OCR, códigos de barras, ViaCEP e pode atualizar o banco ao abrir. public_tracking.py atende links assinados com validade de 90 dias, antes do login interno. Evite abrir URLs geradas em testes.

## Regras atuais que precisam de regressão

- Na cotação, cada calça soma 0,60 kg e R$ 99,00. A NF manual positiva substitui a estimativa. Sacolas, regatas, bodys e outros somam peso sem parcela específica na estimativa de valor. Validar essa regra com o proprietário.
- Camisetas e T-shirts pesam 0,25 kg cada na cotação. Em logistics.WEIGHTS são 0,28 e 0,20 kg respectivamente. O teste registra a divergência até a definição comercial.
- Com divisão, arredondar para cima o peso líquido dividido por (limite menos 0,4 kg). Somar 0,4 kg por volume. Padrão de 50 kg ou 30 kg para Correios/J&T/Azul. Há opção sem divisão e ajustes manuais.
- Peças por volume arredondadas para cima. Até 15, 30, 60, 120 e acima de 120 usam respectivamente 40×30×20, 50×40×30, 60×45×35, 80×50×40 e 100×60×50 cm. Cubagem total em m³ corresponde ao produto das medidas em cm multiplicado pelos volumes e dividido por um milhão.
- Tarifas por cidade e UF. Suprimir nomes já contemplados online conforme comparação textual. Carvalima até 10, 30 e 70 kg custa R$ 84,33, 138,39 e 210,83 respectivamente. Acima disso, adicionar R$ 2,90/kg excedente. Somar Transbessa de R$ 30 por volume.
- Frenet consulta Jaraguá e trata Jadlog via Goiânia com Transbessa por volume. Correios direto usa PAC e SEDEX, até 30 kg por volume, maior lado até 100 cm e soma até 200 cm. Ratear centavos sem perder o total e validar cobertura.
- Conferir destino, peças, peso, volumes, medidas, prazo, preço, opções selecionadas e texto editável antes de compartilhar. O teste atual verifica edição em reexecução com dados estáveis.

## Ambiente e testes

Linux com libseccomp.so.2, Tesseract e idioma por. Python 3.11.18 do perfil sugerido pelo devcontainer falhou na análise de app.py, linha 945, por aspas reutilizadas em f-string. Homologação da suíte em CPython 3.12.14 com Streamlit 1.68.0, pytest 9.2.0 e Tesseract 5.5.0. Este resultado não certifica a implantação de produção.

Na raiz, em ambiente limpo sem configurações privadas, instale previamente as dependências de desenvolvimento. Os pacotes de sistema estão em packages.txt. Use um diretório externo ao checkout. A lista congelada registra as versões instaladas para esta plataforma e complementa requirements.txt.

```sh
export UV_CACHE_DIR=/tmp/unicam-uv
uv venv --python 3.12.14 /workspace/unicam-312
uv pip install --python /workspace/unicam-312/bin/python -r requirements.txt -r tests/requirements-linux-py312.txt
uv pip check --python /workspace/unicam-312/bin/python
tesseract --list-langs
```

Nesta máquina o modelo por foi instalado separadamente em /workspace/unicam-ocr. Para reproduzir onde o pacote de idioma estiver ausente, baixe o modelo oficial antes do teste e valide o hash da cópia homologada.

```sh
set -e
mkdir -p /workspace/unicam-ocr
curl -fsSL https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/por.traineddata -o /workspace/unicam-ocr/por.traineddata
echo 'c4932b937207a9514b7514d518b931a99938c02a28a5a5a553f8599ed58b7deb  /workspace/unicam-ocr/por.traineddata' | sha256sum -c -
export TESSDATA_PREFIX=/workspace/unicam-ocr
```

Se por já estiver instalado pelo sistema, use o diretório padrão do Tesseract. Execute a partir da raiz, em processo exclusivo e sem plugins externos:

```sh
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /workspace/unicam-312/bin/python -B -m pytest -q -p no:cacheprovider --tb=short tests
```

tests/conftest.py carrega um filtro seccomp antes de importar os módulos de aplicação, sincroniza threads e restringe conexões e envios inclusive em subprocessos. A coleta falha se o filtro não puder ser ativado. Um teste verifica o bloqueio local. O processo usa HOME temporário e ambiente reduzido. Não use servidor Streamlit, segredos locais ou aplicação publicada. O filtro vale para o processo da suíte e descendentes. Para CI futura, acrescente isolamento de rede do executor.

## Registro da execução de referência

- 25 aprovados, 0 reprovados, 0 pulados e 0 bloqueados dentro da suíte. Foram 1 de isolamento, 3 de pedidos/divisão/etiquetas, 5 de rastreamento, 4 de cotação dos Correios, 11 de interface e 1 de OCR. A planilha é simulada em memória. PDFs e imagem são sintéticos. O login é substituído por um perfil fictício. Nenhuma mensagem é enviada.
- Incompatibilidade confirmada fora da suíte no Python 3.11. O caminho relativo inicial do AppTest foi corrigido nos testes.
- Bloqueados para homologação integrada até obter definições e ambiente independente: RLS, RPC, autenticação real de teste, Edge Function e agendamentos. Nenhum acesso à produção autorizado.
- Ainda sem casos automatizados para todos os produtos, NF-e/DANFE, histórico completo, navegador móvel, concorrência entre abas, recuperação após reinício, links públicos, falhas parciais das APIs e restauração. Os 272 casos da etapa anterior eram uma estimativa de planejamento.

## Pendências de infraestrutura

O proprietário deve conferir em modo de leitura o repositório, branch, app.py, SHA do último deploy bem-sucedido, URL pública e Python no Streamlit. No Supabase confirmar RLS e políticas por operação e cargo de profiles, historico e rastreamentos, restrições de unicidade e funções unicam_listar_vendedores e unicam_nomes_envio. Reproduzir em banco independente vazio com dados fictícios. Validar acesso cruzado e usuário inativo.

**PEND-SUPABASE-001** permanece aberta. O código da Edge Function atualizar-rastreios V2 e seus agendamentos não foram localizados na referência auditada. Solicitar inventário administrativo sem segredos de revisão implantada, fonte, periodicidade, fuso, última execução, falhas e tratamento de duplicidade. Verificar concorrência com o painel antes de reproduzir em homologação. Manter os agendamentos de teste desligados. Não alterar produção.

## Backup e reversão

Antes de futura implantação, registrar o SHA efetivamente publicado, dependências, políticas, funções, agendamentos e configurações sem valores secretos. Confirmar retenção, recuperação pontual e cobertura de Auth e Storage. Preservar cópias protegidas independentes de banco, objetos e funções. Ensaiar restauração em infraestrutura segregada com acesso restrito, conferir contagens, vínculos, RLS e tempo de recuperação. Usar somente massa sintética no desenvolvimento.

Se houver erro de cálculo, exposição, falha de login ou perda de dados, suspender a implantação e obter aprovação para voltar ao artefato anterior verificado. Preservar gravações recentes com migrações retrocompatíveis. Restaurar banco somente com autorização específica e reconciliação do período afetado. Revalidar login, histórico, cotação e rastreamento antes de retomar.

## Roadmap e proposta de rascunhos para a Etapa 3

1. Homologar as regras divergentes e completar os testes de referência e de acesso em ambiente isolado.
2. Separar o modelo persistível da cotação das chaves de widgets em app.py. Incluir itens por categoria, endereço mínimo, peso, medidas, regra, volumes, NF, opções, preços com horário e texto manual. Evitar que o hash da mensagem substitua a edição.
3. Planejar em database.py gravações por usuário, identificador estável e revisão, com RLS por proprietário, expiração e minimização de dados. Salvar alterações confirmadas com intervalo curto, repetição idempotente, indicador de falha e controle de conflito entre abas. Separar rascunho e histórico oficial.
4. Após autenticação, oferecer retomar, descartar ou iniciar. Restaurar antes de criar widgets, sem disparar cotação externa. Marcar preços vencidos e solicitar revalidação. Limpar estado local no logout e impedir acesso por outro usuário.
5. Testar reconexão, suspensão móvel, edição, falha de gravação, concorrência, retorno após reinício e finalização única. Só depois avaliar implantação com autorização. Nenhuma mudança funcional ou SQL nesta etapa.
