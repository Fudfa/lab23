## Задача

Closes #<issue> · SPEC: <ID> · Спека: specs/<NNN>-<short>.md

## Что сделано

-

## Как проверить

1. `gh pr checkout <номер>`
2. `docker compose up --build`
3. <шаги сценария из критериев приёмки>
4. `docker compose run --rm app pytest`

## Ограничения и что не проверено

-

## Чек-лист автора

- [ ] Критерии приёмки из SPEC и спеки задачи выполнены
- [ ] «Готово» из AGENTS.md пройдено целиком
- [ ] Ревьюер по ротации (SPEC §3.2) указан в Reviewers и Assignees
