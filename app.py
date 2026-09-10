from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
import psycopg2.errors
import os
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)

# Ajuste suas credenciais de acesso ao PostgreSQL
app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('PSQL_STRING_HML')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = os.getenv('CHAVE_FLASH')
db = SQLAlchemy(app)


# --- FUNÇÃO AUXILIAR DE TRATAMENTO DE ERROS DO BANCO ---
def salvar_no_banco(mensagem_sucesso="Operação realizada com sucesso!"):
    """
    Executa o commit no banco de dados capturando exceções conhecidas e genéricas.
    Retorna True em caso de sucesso e False em caso de falha.
    """
    try:
        db.session.commit()
        flash(mensagem_sucesso, "success")
        return True

    except IntegrityError as e:
        db.session.rollback()  # Limpa a transação com falha
        
        # Identifica se é erro de duplicação/unicidade
        if isinstance(e.orig, psycopg2.errors.UniqueViolation) or "uq_" in str(e).lower():
            flash("O registro digitado já existe no sistema (nome duplicado)!", "danger")
        
        # Identifica se é violação de Chave Estrangeira
        elif isinstance(e.orig, psycopg2.errors.ForeignKeyViolation):
            flash("Não é possível remover/alterar este registro pois ele está em uso por outras peças!", "danger")
        
        else:
            flash("Violação de integridade nos dados inseridos.", "danger")
            
        return False

    except OperationalError:
        db.session.rollback()
        flash("Falha de conexão com o banco de dados. Tente novamente em instantes.", "danger")
        return False

    except SQLAlchemyError:
        db.session.rollback()
        flash("Erro interno no banco de dados. Operação cancelada.", "danger")
        return False

    except Exception:
        db.session.rollback()
        flash("Ocorreu um erro inesperado na aplicação.", "danger")
        return False


# --- MODELOS DO BANCO DE DADOS (Mapeados para o schema apothema_main) ---

class Cor(db.Model):
    __tablename__ = 'cores'
    __table_args__ = {'schema': 'apothema_main'}

    Cod_Cor = db.Column('cod_cor', db.Integer, primary_key=True)
    Nome_Cor = db.Column('nome_cor', db.String(50), nullable=False)

    pecas = db.relationship('Peca', backref='cor', cascade="all, delete-orphan")

class Tipo(db.Model):
    __tablename__ = 'tipos'
    __table_args__ = {'schema': 'apothema_main'}

    Cod_Tipo = db.Column('cod_tipo', db.Integer, primary_key=True)
    Nome_Tipo = db.Column('nome_tipo', db.String(50), nullable=False)

    pecas = db.relationship('Peca', backref='tipo', cascade="all, delete-orphan")

class Peca(db.Model):
    __tablename__ = 'pecas'
    __table_args__ = {'schema': 'apothema_main'}

    Cod_Peca = db.Column('cod_peca', db.Integer, primary_key=True)
    Quantidade = db.Column('quantidade', db.Integer, nullable=False, default=0)
    Cod_Tipo = db.Column('cod_tipo', db.Integer, db.ForeignKey('apothema_main.tipos.cod_tipo'), nullable=False)
    Cod_Cor = db.Column('cod_cor', db.Integer, db.ForeignKey('apothema_main.cores.cod_cor'), nullable=False)


# Garante que o schema 'apothema_main' e as tabelas sejam criadas se ainda não existirem
with app.app_context():
    db.session.execute(db.text("CREATE SCHEMA IF NOT EXISTS apothema_main;"))
    db.session.commit()
    db.create_all()


# --- ROTAS DA APLICAÇÃO ---

@app.route('/')
def index():
    busca = request.args.get('busca', '').strip()
    ordem_por = request.args.get('ordem_por', 'tipo')  # padrão: tipo
    direcao = request.args.get('direcao', 'asc')       # padrão: asc

    # Consulta base juntando com Cor e Tipo para poder ordenar por nome
    query = Peca.query.join(Tipo).join(Cor)

    # Filtro de busca por nome de tipo ou nome de cor
    if busca:
        query = query.filter(
            (Tipo.Nome_Tipo.ilike(f'%{busca}%')) | 
            (Cor.Nome_Cor.ilike(f'%{busca}%'))
        )

    # Definindo a ordenação
    if ordem_por == 'tipo':
        coluna = Tipo.Nome_Tipo
    elif ordem_por == 'cor':
        coluna = Cor.Nome_Cor
    elif ordem_por == 'quantidade':
        coluna = Peca.Quantidade
    else:
        coluna = Tipo.Nome_Tipo

    if direcao == 'desc':
        query = query.order_by(coluna.desc())
    else:
        query = query.order_by(coluna.asc())

    pecas = query.all()
    cores = Cor.query.all()
    tipos = Tipo.query.all()

    # Se a requisição veio do HTMX (busca ou ordenação), renderiza apenas o fragmento da tabela
    if request.headers.get('HX-Request'):
        return render_template(
            'partials/tabela_estoque.html', 
            pecas=pecas, 
            busca=busca, 
            ordem_por=ordem_por, 
            direcao=direcao
        )

    return render_template(
        'index.html', 
        pecas=pecas, 
        cores=cores, 
        tipos=tipos, 
        busca=busca, 
        ordem_por=ordem_por, 
        direcao=direcao
    )

@app.route('/cadastrar-cor', methods=['POST'])
def cadastrar_cor():
    nome = request.form.get('nome', '').strip()
    if nome:
        nova_cor = Cor(Nome_Cor=nome)
        db.session.add(nova_cor)
        salvar_no_banco("Cor cadastrada com sucesso!")
    else:
        flash("O nome da cor não pode ser vazio.", "danger")

    return redirect(url_for('index'))

@app.route('/cadastrar-tipo', methods=['POST'])
def cadastrar_tipo():
    nome = request.form.get('nome', '').strip()
    if nome:
        novo_tipo = Tipo(Nome_Tipo=nome)
        db.session.add(novo_tipo)
        salvar_no_banco("Tipo cadastrado com sucesso!")
    else:
        flash("O nome do tipo não pode ser vazio.", "danger")

    return redirect(url_for('index'))

@app.route('/cadastrar-peca', methods=['POST'])
def cadastrar_peca():
    cod_cor = request.form.get('cod_cor')
    cod_tipo = request.form.get('cod_tipo')
    
    try:
        quantidade = int(request.form.get('quantidade', 0))
    except ValueError:
        quantidade = 0
    
    if cod_cor and cod_tipo:
        # Verifica se já existe essa combinação de peça no estoque
        peca_existente = Peca.query.filter_by(Cod_Cor=cod_cor, Cod_Tipo=cod_tipo).first()
        if peca_existente:
            peca_existente.Quantidade += quantidade
            salvar_no_banco("Quantidade atualizada no estoque existente!")
        else:
            nova_peca = Peca(Cod_Cor=cod_cor, Cod_Tipo=cod_tipo, Quantidade=quantidade)
            db.session.add(nova_peca)
            salvar_no_banco("Peça adicionada ao estoque com sucesso!")
    else:
        flash("Selecione uma Cor e um Tipo válidos.", "danger")

    return redirect(url_for('index'))

# Rota HTMX para somar/subtrair
@app.route('/alterar-quantidade/<int:cod_peca>/<string:acao>', methods=['POST'])
def alterar_quantidade(cod_peca, acao):
    peca = db.get_or_404(Peca, cod_peca)
    
    if acao == 'somar':
        peca.Quantidade += 1
    elif acao == 'subtrair' and peca.Quantidade > 0:
        peca.Quantidade -= 1
        
    sucesso = salvar_no_banco("Quantidade alterada!")
    
    if sucesso:
        return str(peca.Quantidade)
    return str(peca.Quantidade), 400  # Retorna HTTP 400 se houver erro ao salvar

@app.route('/deletar-peca/<int:cod_peca>', methods=['POST'])
def deletar_peca(cod_peca):
    peca = db.get_or_404(Peca, cod_peca)
    
    db.session.delete(peca)
    salvar_no_banco("Peça removida do estoque!")
    
    return redirect(url_for('index'))

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)