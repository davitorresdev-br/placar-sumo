# 🏆 Placar Sumô

Placar eletrônico ao vivo das lutas de **robôs de sumô** da Semana das Engenharias do Senac. O sistema monta a chave do torneio, aplica as regras de cada luta e mostra o placar em tempo real para o público.

## ✨ Funcionalidades
- Placar público ao vivo
- Painel dos juízes para registrar pontos e resultados
- Chave do torneio gerada automaticamente
- Cadastro das equipes e login dos líderes

## 🛠️ Stack
Python · Flask · MongoDB (pymongo) · gevent · HTML/CSS/JS

## 🚀 Como rodar
```bash
pip install -r requirements.txt
cp .env.example .env          # preencha SECRET_KEY e as credenciais do responsável
python servidor.py            # abre em http://localhost:8080
```
Sem `MONGODB_URI`, o app roda com um banco em memória (modo de desenvolvimento).
Para cadastrar equipes logo na inicialização, copie `equipes_iniciais.example.json` para `equipes_iniciais.json` e edite.

## 📁 Estrutura
```
app/regras    → regras da luta e da chave
app/servicos  → torneio, equipes, contas e estado
app/rotas     → API pública e do painel
site/         → front-end compilado
```
