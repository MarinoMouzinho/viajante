from flask import Flask
from app.database.repositorios import inicializar_banco
from app.web.routes import web
from app.web.admin import admin

def criar_aplicacao() -> Flask:
    inicializar_banco()
    aplicacao = Flask(
        __name__,
        template_folder="../templates",
        static_folder="../static"
    )
    aplicacao.register_blueprint(web)
    aplicacao.register_blueprint(admin)
    return aplicacao

if __name__ == "__main__":
    criar_aplicacao().run(
        host="127.0.0.1",
        port=5000
    )
