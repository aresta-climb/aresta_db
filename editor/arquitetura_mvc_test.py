# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import ast
import os
from pathlib import Path


def get_python_files(directory):
    for root, _, files in os.walk(directory):
        for file in files:
            if file.endswith(".py"):
                yield os.path.join(root, file)


def get_model_private_methods(models_dir):
    """
    Analisa todos os arquivos na pasta models e extrai os nomes
    de todos os metodos que comecam com '_' (e não terminam com '__').
    """
    private_methods = set()
    for filepath in get_python_files(models_dir):
        try:
            with open(filepath, encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=filepath)
        except SyntaxError:
            continue

        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                if node.name.startswith("_") and not node.name.endswith("__"):
                    private_methods.add(node.name)
    return private_methods


def check_architecture_violations():
    editor_dir = Path(__file__).parent
    models_dir = editor_dir / "models"

    # Coleta todas as funções privadas (iniciando com '_') definidas dentro de models/
    model_private_methods = get_model_private_methods(models_dir)

    violations = []

    for filepath in get_python_files(editor_dir):
        path_obj = Path(filepath)
        # Ignora este proprio arquivo e pastas de __pycache__ etc
        if (
            path_obj.name == "arquitetura_mvc_test.py"
            or "venv" in path_obj.parts
            or ".venv" in path_obj.parts
        ):
            continue

        try:
            with open(filepath, encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=filepath)
        except SyntaxError:
            continue

        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Attribute):
                    attr_name = node.func.attr

                    is_self_call = (
                        isinstance(node.func.value, ast.Name) and node.func.value.id == "self"
                    )

                    if not is_self_call:
                        # Regra 1: metodos privados do Model soh podem ser chamados de models/ e commands/
                        if attr_name in model_private_methods:
                            is_in_models = "models" in path_obj.parts
                            is_in_commands = "commands" in path_obj.parts

                            if not (is_in_models or is_in_commands):
                                violations.append(
                                    f"{path_obj.relative_to(editor_dir)}:{node.lineno} - Chamada a metodo protegido '{attr_name}' "
                                    f"(pertencente a models/) em objeto externo fora das pastas permitidas (models/ ou commands/)."
                                )

                        # Regra 2: obj.__* nunca pode ser chamado externamente (deve ser chamado apenas no proprio 'self')
                        if attr_name.startswith("__") and not attr_name.endswith("__"):
                            violations.append(
                                f"{path_obj.relative_to(editor_dir)}:{node.lineno} - Chamada a metodo privado '{attr_name}' "
                                f"em objeto externo. Metodos '__*' so podem ser chamados em 'self'."
                            )

                    # Regra 4: É estritamente proibido chamar beginMacro ou endMacro diretamente no QUndoStack
                    if attr_name in ("beginMacro", "endMacro"):
                        violations.append(
                            f"{path_obj.relative_to(editor_dir)}:{node.lineno} - Chamada proibida a '{attr_name}'. "
                            f"O uso direto de beginMacro/endMacro do Qt impede a serialização no diário de recuperação. "
                            f"Utilize 'CmdMacro' em seu lugar."
                        )

                # Regra 3: Apenas controllers e commands podem instanciar classes de commands (Cmd*)
                if isinstance(node.func, ast.Name):
                    class_name = node.func.id
                    if class_name.startswith("Cmd"):
                        is_in_controllers = "controllers" in path_obj.parts
                        is_in_commands = "commands" in path_obj.parts
                        is_test_file = (
                            path_obj.name.endswith("_test.py") or "tests" in path_obj.parts
                        )
                        is_in_legacy_views = "legacy_views" in path_obj.parts

                        if not (
                            is_in_controllers
                            or is_in_commands
                            or is_test_file
                            or is_in_legacy_views
                        ):
                            violations.append(
                                f"{path_obj.relative_to(editor_dir)}:{node.lineno} - Instanciação do comando '{class_name}' "
                                f"fora das pastas permitidas (controllers/ ou commands/)."
                            )

    return violations


def test_arquitetura_mvc_privacidade_metodos():
    violations = check_architecture_violations()
    if violations:
        msg = "Violacoes de arquitetura encontradas:\n" + "\n".join(violations)
        assert False, msg


def test_todos_comandos_implementam_serializacao_e_deserializacao():
    """
    Garante que qualquer classe de comando (Cmd*) implemente serializar() e deserializar(),
    além de estar registrada para reconstrução a partir do diário de comandos.
    """
    import importlib
    import inspect

    from PySide6.QtGui import QUndoCommand

    from editor.commands.comandos_protobuf import deserializar_comando

    commands_dir = Path(__file__).parent / "commands"
    classes_comando: list[type] = []

    for filepath in commands_dir.glob("*.py"):
        if filepath.name.endswith("_test.py") or filepath.name.startswith("__"):
            continue
        modulo_nome = f"editor.commands.{filepath.stem}"
        modulo = importlib.import_module(modulo_nome)
        for nome_obj, obj in inspect.getmembers(modulo, inspect.isclass):
            if (
                nome_obj.startswith("Cmd")
                and issubclass(obj, QUndoCommand)
                and obj is not QUndoCommand
            ):
                classes_comando.append(obj)

    assert len(classes_comando) > 0, (
        "Nenhuma classe de comando encontrada para teste de arquitetura."
    )

    for cls in classes_comando:
        nome_classe = cls.__name__
        # 1. Deve ter método serializar
        assert hasattr(cls, "serializar"), (
            f"Comando '{nome_classe}' não implementa o método serializar()."
        )
        assert callable(cls.serializar), f"'{nome_classe}.serializar' não é chamável."

        # 2. Deve ter método estático/classmethod deserializar
        assert hasattr(cls, "deserializar"), (
            f"Comando '{nome_classe}' não implementa o método deserializar()."
        )
        assert callable(cls.deserializar), f"'{nome_classe}.deserializar' não é chamável."

        # 3. Deve ser reconhecido pela factory global deserializar_comando
        try:
            deserializar_comando({"classe": nome_classe}, model=None)
        except ValueError as e:
            if "Classe de comando desconhecida" in str(e):
                assert False, (
                    f"Comando '{nome_classe}' não está registrado na factory global deserializar_comando: {e}"
                )
        except Exception:
            # Qualquer exceção de parsing de campos internos é esperada pois passamos dados vazios,
            # mas NÃO deve ser ValueError de classe desconhecida.
            pass


def test_proibicao_uso_comandos_legados_fora_da_deserializacao():
    """
    Guarda AST estrita:
    1. Proíbe qualquer importação ou instanciação de comandos_legados e de suas 12 classes
       fora de editor/commands/comandos_legados.py, editor/commands/comandos_legados_test.py
       e da função deserializar_comando em editor/commands/comandos_protobuf.py.
    2. Garante que todos os 7 comandos canônicos e 12 comandos legados (total 19)
       estão registrados e são aceitos por deserializar_comando.
    """
    CLASSES_LEGADAS = {
        "CmdAlterarPrimitivo",
        "CmdRenomearEscalada",
        "CmdAlterarOneof",
        "CmdAlterarRepeatedItem",
        "CmdAlterarMultiplosRepeatedItems",
        "CmdAlterarMetadadosCaminhoNovo",
        "CmdAlterarCampoImagem",
        "CmdInserirImagemMarkdown",
        "CmdInserirBotaoMarkdown",
        "CmdAdicionarMapaArquivo",
        "CmdSubstituirImagemMemoria",
        "CmdMigrarSetor",
    }
    COMANDOS_CANONICOS = {
        "CmdAlterarCampo",
        "CmdAlterarImagem",
        "CmdAlterarAnexo",
        "CmdAdicionarRepeated",
        "CmdRemoverRepeated",
        "CmdMoverRepeated",
        "CmdMacro",
    }

    editor_dir = Path(__file__).parent
    violacoes = []

    for filepath in get_python_files(editor_dir):
        path_obj = Path(filepath)

        # Arquivos autorizados a conter referências aos comandos legados
        if (
            path_obj.name == "arquitetura_mvc_test.py"
            or path_obj.name == "comandos_legados.py"
            or path_obj.name == "comandos_legados_test.py"
            or "venv" in path_obj.parts
            or ".venv" in path_obj.parts
        ):
            continue

        try:
            with open(filepath, encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=filepath)
        except SyntaxError:
            continue

        rel_path = path_obj.relative_to(editor_dir)

        # Para comandos_protobuf.py, apenas o import interno de COMANDOS_LEGADOS_MAP em deserializar_comando é tolerado
        if path_obj.name == "comandos_protobuf.py":
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    if node.module and "comandos_legados" in node.module:
                        nomes_importados = [alias.name for alias in node.names]
                        if nomes_importados != ["COMANDOS_LEGADOS_MAP"]:
                            violacoes.append(
                                f"{rel_path}:{node.lineno} - comandos_protobuf.py só pode importar 'COMANDOS_LEGADOS_MAP', mas importou: {nomes_importados}"
                            )
                elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    if node.func.id in CLASSES_LEGADAS:
                        violacoes.append(
                            f"{rel_path}:{node.lineno} - Instanciação proibida da classe legada '{node.func.id}' em comandos_protobuf.py."
                        )
            continue

        # Em qualquer outro arquivo do editor: PROIBIÇÃO TOTAL de import ou uso das 12 classes
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if "comandos_legados" in alias.name:
                        violacoes.append(
                            f"{rel_path}:{node.lineno} - Import proibido de '{alias.name}'. O módulo comandos_legados é restrito à deserialização."
                        )
            elif isinstance(node, ast.ImportFrom):
                if node.module and "comandos_legados" in node.module:
                    violacoes.append(
                        f"{rel_path}:{node.lineno} - Import proibido de 'editor.commands.comandos_legados'. "
                        f"O módulo comandos_legados é restrito à deserialização."
                    )
                for alias in node.names:
                    if alias.name in CLASSES_LEGADAS:
                        violacoes.append(
                            f"{rel_path}:{node.lineno} - Import proibido da classe legada '{alias.name}'. "
                            f"Utilize os comandos canônicos em comandos_protobuf.py."
                        )
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id in CLASSES_LEGADAS:
                    violacoes.append(
                        f"{rel_path}:{node.lineno} - Instanciação proibida da classe legada '{node.func.id}'. "
                        f"Utilize os comandos canônicos em comandos_protobuf.py."
                    )

    assert not violacoes, "Violações de proibição de comandos legados encontradas:\n" + "\n".join(
        violacoes
    )

    # Validação do registro completo em deserializar_comando
    from editor.commands.comandos_legados import COMANDOS_LEGADOS_MAP
    from editor.commands.comandos_protobuf import deserializar_comando

    assert set(COMANDOS_LEGADOS_MAP.keys()) == CLASSES_LEGADAS, (
        f"COMANDOS_LEGADOS_MAP incompleto: esperado {CLASSES_LEGADAS}, obtido {set(COMANDOS_LEGADOS_MAP.keys())}"
    )

    total_esperado = COMANDOS_CANONICOS | CLASSES_LEGADAS
    assert len(total_esperado) == 19

    for nome_classe in total_esperado:
        try:
            deserializar_comando({"classe": nome_classe}, model=None)
        except ValueError as e:
            if "Classe de comando desconhecida" in str(e):
                assert False, (
                    f"Comando '{nome_classe}' não reconhecido por deserializar_comando: {e}"
                )
        except Exception:
            # Erros de dados vazios são normais, o que importa é não ser rejeitado como classe desconhecida
            pass


def test_proibicao_instanciacao_logger_fora_de_registro_log():
    """
    Guarda AST estrita:
    Proíbe invocação direta de logging.getLogger ou instanciação de logging.Logger
    em qualquer arquivo Python de produção sob editor/, exceto editor/core/registro_log.py.
    Todos os módulos do editor devem usar obter_logger(...) de editor.core.registro_log.
    """
    editor_dir = Path(__file__).parent
    violacoes = []

    for filepath in get_python_files(editor_dir):
        path_obj = Path(filepath)
        if (
            path_obj.name.endswith("_test.py")
            or path_obj.name == "registro_log.py"
            or "venv" in path_obj.parts
            or ".venv" in path_obj.parts
        ):
            continue

        with open(filepath, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=filepath)

        rel_path = path_obj.relative_to(editor_dir)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                nome_chamada = None
                if isinstance(node.func, ast.Attribute) and node.func.attr in (
                    "getLogger",
                    "Logger",
                ):
                    nome_chamada = node.func.attr
                elif isinstance(node.func, ast.Name) and node.func.id in ("getLogger", "Logger"):
                    nome_chamada = node.func.id

                if nome_chamada is not None:
                    violacoes.append(
                        f"{rel_path}:{node.lineno} - Chamada proibida a '{nome_chamada}'. "
                        f"Use 'obter_logger' de 'editor.core.registro_log'."
                    )

    assert not violacoes, "Violações de padronização de logger encontradas:\n" + "\n".join(
        violacoes
    )


def _iterar_arquivos_producao(
    diretorios: list[Path], ignorar_partes: set[str], ignorar_nomes: set[str]
):
    for diretorio in diretorios:
        if not diretorio.exists():
            continue
        for filepath in get_python_files(diretorio):
            path_obj = Path(filepath)
            if (
                path_obj.name.endswith("_test.py")
                or path_obj.name.endswith("_fake.py")
                or path_obj.name in ignorar_nomes
                or "venv" in path_obj.parts
                or ".venv" in path_obj.parts
                or any(parte in path_obj.parts for parte in ignorar_partes)
            ):
                continue
            yield path_obj


def test_proibicao_qmessagebox_fora_de_dialogos_mensagem():
    """
    Guarda AST estrita:
    Proíbe invocação ou uso de QMessageBox fora de `editor/views/dialogos_mensagem.py`
    (exceto checagem `isinstance(..., QMessageBox)`). Todo diálogo modal de aviso, erro,
    informação ou confirmação deve passar pelo funil central em `dialogos_mensagem.py`.
    """
    raiz_repo = Path(__file__).parent.parent
    diretorios = [raiz_repo / "editor", raiz_repo / "coleta_de_betas" / "curadoria"]
    violacoes: list[str] = []

    for path_obj in _iterar_arquivos_producao(
        diretorios,
        ignorar_partes={"caos", "release_tools"},
        ignorar_nomes={"dialogos_mensagem.py"},
    ):
        with open(path_obj, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=str(path_obj))

        rel_path = path_obj.relative_to(raiz_repo)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id == "QMessageBox":
                    violacoes.append(
                        f"{rel_path}:{node.lineno} - Instanciação direta de 'QMessageBox'. "
                        f"Use 'editor.views.dialogos_mensagem'."
                    )
                elif (
                    isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "QMessageBox"
                ):
                    violacoes.append(
                        f"{rel_path}:{node.lineno} - Chamada direta a 'QMessageBox.{node.func.attr}'. "
                        f"Use 'editor.views.dialogos_mensagem'."
                    )
            elif (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == "QMessageBox"
            ):
                violacoes.append(
                    f"{rel_path}:{node.lineno} - Referência direta a 'QMessageBox.{node.attr}'. "
                    f"Use 'BotaoPadrao' ou funções de 'editor.views.dialogos_mensagem'."
                )

    assert not violacoes, (
        "Violações de uso direto de QMessageBox fora de dialogos_mensagem.py:\n"
        + "\n".join(violacoes)
    )


def test_proibicao_dialogos_sistema_fora_de_dialogos_sistema():
    """
    Guarda AST estrita:
    Proíbe uso direto de `QFileDialog`, `QColorDialog`, `QInputDialog` e `QDesktopServices`
    em módulos de produção de `editor/` e `coleta_de_betas/curadoria/` fora de
    `editor/views/dialogos_sistema.py` (com exceção explícita de `servico_loja.py`, que
    injeta `abridor_url` por construtor).
    """
    raiz_repo = Path(__file__).parent.parent
    diretorios = [raiz_repo / "editor", raiz_repo / "coleta_de_betas" / "curadoria"]
    simbolos_proibidos = {"QFileDialog", "QColorDialog", "QInputDialog", "QDesktopServices"}
    violacoes: list[str] = []

    for path_obj in _iterar_arquivos_producao(
        diretorios,
        ignorar_partes={"caos", "release_tools"},
        ignorar_nomes={"dialogos_sistema.py", "servico_loja.py"},
    ):
        with open(path_obj, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=str(path_obj))

        rel_path = path_obj.relative_to(raiz_repo)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id in simbolos_proibidos:
                    violacoes.append(
                        f"{rel_path}:{node.lineno} - Uso direto de '{node.func.id}'. "
                        f"Use 'editor.views.dialogos_sistema'."
                    )
                elif (
                    isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id in simbolos_proibidos
                ):
                    violacoes.append(
                        f"{rel_path}:{node.lineno} - Chamada direta a '{node.func.value.id}.{node.func.attr}'. "
                        f"Use 'editor.views.dialogos_sistema'."
                    )
            elif (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id in simbolos_proibidos
            ):
                violacoes.append(
                    f"{rel_path}:{node.lineno} - Referência direta a '{node.value.id}.{node.attr}'. "
                    f"Use 'editor.views.dialogos_sistema'."
                )

    assert not violacoes, (
        "Violações de uso direto de diálogos nativos fora de dialogos_sistema.py:\n"
        + "\n".join(violacoes)
    )


def _handler_eh_except_amplo(handler: ast.ExceptHandler) -> bool:
    if handler.type is None:
        return True
    if isinstance(handler.type, ast.Name) and handler.type.id in ("Exception", "BaseException"):
        return True
    if isinstance(handler.type, ast.Tuple):
        return any(
            isinstance(el, ast.Name) and el.id in ("Exception", "BaseException")
            for el in handler.type.elts
        )
    return False


def _bloco_tem_observabilidade_ou_propagacao(stmts: list[ast.stmt]) -> bool:
    metodos_validos = {
        "warning",
        "error",
        "critical",
        "exception",
        "set_exception",
        "reportar_erro",
        "reportar_erro_acp",
        "registrar_falha_externa",
        "capturar_excecao",
        "capturar_falha_submissao",
        "exibir_erro",
        "exibir_aviso",
        "exibir_dialogo_erro_salvamento",
        "_tratar_falha_fatal_transicao",
    }
    for stmt in stmts:
        for node in ast.walk(stmt):
            if isinstance(node, ast.Raise):
                return True
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id in metodos_validos:
                    return True
                if isinstance(node.func, ast.Attribute) and node.func.attr in metodos_validos:
                    return True
    return False


def test_proibicao_except_amplo_sem_observabilidade():
    """
    Guarda AST estrita:
    Proíbe `except:`, `except Exception` e `except BaseException` que engulam exceções
    sem propagar (`raise`/`set_exception`) nem registrar observabilidade (`logger.warning/error`,
    `reportar_erro`, `registrar_falha_externa`, `capturar_*`, `exibir_erro/aviso`).
    """
    raiz_repo = Path(__file__).parent.parent
    diretorios = [raiz_repo / "editor", raiz_repo / "coleta_de_betas" / "curadoria"]
    violacoes: list[str] = []

    for path_obj in _iterar_arquivos_producao(
        diretorios,
        ignorar_partes={"caos", "release_tools"},
        ignorar_nomes={"telemetria.py", "registro_log.py", "captura_qt.py"},
    ):
        with open(path_obj, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=str(path_obj))

        rel_path = path_obj.relative_to(raiz_repo)
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler) and _handler_eh_except_amplo(node):
                if not _bloco_tem_observabilidade_ou_propagacao(node.body):
                    violacoes.append(
                        f"{rel_path}:{node.lineno} - Bloco except amplo sem observabilidade ou propagação. "
                        f"Use logger.warning/error, reportar_erro, registrar_falha_externa ou propague a exceção."
                    )

    assert not violacoes, "Violações de except amplo silencioso encontradas:\n" + "\n".join(
        violacoes
    )


def test_proibicao_print_fora_de_cli():
    """
    Guarda AST estrita:
    Proíbe chamadas a `print(...)` em módulos de produção sob `editor/` fora de pontos CLI explícitos.
    Use `obter_logger(...)` de `editor.core.registro_log`.
    """
    raiz_repo = Path(__file__).parent.parent
    editor_dir = raiz_repo / "editor"
    violacoes: list[str] = []

    for path_obj in _iterar_arquivos_producao(
        [editor_dir],
        ignorar_partes={"caos", "release_tools"},
        ignorar_nomes={"build.py", "main.py"},
    ):
        with open(path_obj, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=str(path_obj))

        rel_path = path_obj.relative_to(raiz_repo)
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "print"
            ):
                violacoes.append(
                    f"{rel_path}:{node.lineno} - Chamada proibida a 'print(...)'. "
                    f"Use 'obter_logger' de 'editor.core.registro_log'."
                )

    assert not violacoes, "Violações de uso de print(...) fora de CLI encontradas:\n" + "\n".join(
        violacoes
    )
