## ADDED Requirements

### Requirement: Smoke Test Pós-Build Recorrente Multiplataforma sem Publicação
Os sub-workflows `build_editor_linux.yml`, `build_editor_windows.yml` e `build_editor_macos.yml` SHALL aceitar input booleano `publicar` (padrão `true`), e `.github/workflows/smoke-pos-build-recorrente.yml` SHALL executá-los com `publicar: false` sob cadência diária condicional (commit novo na `main` ou piso mínimo de 7 dias, sem re-executar no mesmo SHA mesmo após falha).

#### Scenario: Smoke recorrente valida Flatpak, PyInstaller Windows e bundles macOS sem publicar no R2/Store
- **WHEN** há novo commit na `main` (ou transcorreram 7 dias desde a última execução real) e `smoke-pos-build-recorrente.yml` dispara
- **THEN** o workflow executa os 3 sub-workflows oficiais com `publicar: false`, validando todos os smoke tests pós-build sem enviar pacotes para o Cloudflare R2 ou Microsoft Store
