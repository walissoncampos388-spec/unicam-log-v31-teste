# Desenvolvimento seguro do UNICAM LOG

- Trabalhe no checkout da tarefa. Antes de editar, confira `git status -sb`, a branch `v4.0-dev` e `git merge-base --is-ancestor e71c8ef961a0b9ebeffbf845f80fbba73ff7e857 HEAD`. Se a referência divergir, pare e esclareça. Preserve mudanças locais.
- Proteja `main`, `v3.9.4` e a antiga `v4.0`. Sem exclusões, merge, force push, implantação, publicação ou mudanças em automações. Faça commits e push apenas no escopo autorizado pelo proprietário.
- Até nova aprovação, limite mudanças a documentação e testes. Não altere interface, regras comerciais, tarifas, planilha ou dados. Registre divergências para decisão e preserve os casos de regressão.
- Nunca conecte testes à produção. Use somente massa sintética e integrações simuladas. Não carregue segredos, dados de clientes, PDFs reais ou cópias do banco. Não solicite nem exponha credenciais em arquivos, logs ou mensagens.
- Execute a suíte isolada descrita em docs/ETAPA-2.md, em processo dedicado. Não inicie o servidor real para testar. O painel pode consultar e gravar automaticamente. Se o isolamento falhar, interrompa a execução. Nunca remova controles ou reduza asserções para obter aprovação.
- Confira o diff e relate testes executados, falhas, bloqueios e lacunas. Exija aprovação específica para alterações funcionais, SQL, novas integrações e publicação. Mantenha a documentação e o plano de reversão atualizados.
