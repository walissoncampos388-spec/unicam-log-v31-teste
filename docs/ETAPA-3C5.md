# Continuidade em homologação

Use somente pedidos fictícios. O fluxo depende da identidade validada por
require_login e da autorização da etapa. Uma falha de autenticação interrompe
a aplicação antes de abrir a fila. Não foi alterado o cookie de sessão existente.

## Limites e privacidade

Uma edição ainda no teclado ou sem transmissão ao Streamlit não tem cópia no
servidor. Não grave clientes, PDFs, credenciais ou mensagens em localStorage,
IndexedDB, parâmetros de URL ou cookies de recuperação. Em aparelho compartilhado,
esses dados poderiam sobreviver à troca de conta ou ficar expostos a scripts.
Antes de alternar de aplicativo, confirme o horário de sincronização.

Se a persistência falhar após o recebimento da edição, a aplicação guarda apenas
o estado serializado do rascunho em memória do processo. Pode incluir nome,
endereço e texto comercial. Não há criptografia da memória. A chave combina
ambiente, vendedor e identificador aleatório da edição. A fila limita cada cópia
a 1.000.000 bytes, dez por vendedor e ambiente e 128 por processo. Ao atingir
um limite, a interface avisa que a edição atual depende da sessão.

A recuperação exige a mesma identidade e processo. Cada cópia expira para leitura
em 15 minutos e a varredura ocorre a cada minuto. A sessão ativa continua com
sua própria edição. Repetir uma tentativa sem mudar o conteúdo não estende o
prazo. Encerrar o processo perde a fila. Não há garantia entre réplicas.
O SQLite privado é exclusivo de testes fictícios. Depois de sete dias por padrão
(UNICAM_RETENTION_DAYS), o rascunho fica indisponível para abertura normal
até renovação explícita pelo titular. A renovação incrementa a revisão e não
renova tarifas. Não há exclusão silenciosa nem mudança no histórico finalizado.

## Verificação

Execute a suíte isolada da ETAPA-2. Para o ensaio adicional, use Python com
Playwright e Chromium instalado no PATH e rode `python -B tests/mobile_layout.py`.
O ensaio usa controles sintéticos e CSS do app, sem iniciar servidor ou consultar
APIs. Não certifica o DOM do Streamlit publicado nem o WebKit.

Em homologação independente, valide em Safari/iPhone e Chrome/Android com
pedidos fictícios. Edite, alterne para o WhatsApp, troque Wi-Fi por dados móveis
e volte. Confira a última confirmação e a quantidade. Simule perda de resposta
após gravação. Ao retomar, confira que existe apenas uma revisão confirmada.
O temporizador de 10 segundos pede uma nova execução autenticada enquanto a
tela estiver conectada. Não há sincronização em segundo plano com a aba suspensa.
Feche a aba durante uma falha de escrita e reabra no mesmo processo. Confira
a opção de recuperar, teste o conflito com uma segunda aba e confirme a ausência
da opção para outra conta. Repita após expiração. Antes de qualquer uso real,
validar RLS, expiração, memória, descarte e política de retenção com o responsável.

## Reversão

Antes de reiniciar, sincronize ou resolva as pendências. Para retornar à versão
anterior, utilize o artefato de desenvolvimento de 8d2308c em ambiente isolado.
Não são necessárias migrações. A versão anterior não bloqueia a leitura dos
rascunhos locais vencidos. Mantenha a pasta de testes privada e isolada.
