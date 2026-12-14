# Unicam Log V4.0 · Demonstração

No Streamlit Community Cloud, crie um aplicativo separado com a branch
`v4.0-demo`, entrada `app.py` e Python 3.12. Deixe Secrets vazio. Não
adicione integrações, dados de clientes, planilhas ou URLs de serviços.
Use uma conta autorizada para acessar o repositório sem torná-lo público.

Comece com acesso privado. Importe os três PDFs internos, calcule o frete,
confira as etiquetas sem valor postal e avance o rastreio. Simule a queda,
edite a quantidade e desative a simulação. Abra uma segunda sessão anônima
e confira que os rascunhos da primeira não aparecem. Teste em celular e
computador antes de liberar o acesso público.

Os dados ficam na memória da sessão. Recarregar ou perder a sessão pode
apagá-los. A simulação de rede é um controle de interface. Não há envio,
autenticação, banco, persistência entre dispositivos ou tarifas comerciais.
O catálogo fechado e os limites reduzem o uso de recursos. O aplicativo
não configura o firewall da plataforma. Para retirar a demonstração do ar,
restrinja o acesso ou exclua apenas o aplicativo de demonstração no painel.

Para rodar os testes em Linux com libseccomp, instale requirements.txt e
pytest 9.2.0 num ambiente Python 3.12 isolado e execute em processo dedicado

```sh
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -B -m pytest -p no:cacheprovider -q tests
```
