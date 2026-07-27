from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from rich.console import Console
from rich.tree import Tree

OBJECT_TYPE_LABELS: dict[str, str] = {
    "Subsystem": "Подсистемы",
    "CommonModule": "Общие модули",
    "SessionParameter": "Параметры сеанса",
    "Role": "Роли",
    "CommonAttribute": "Общие реквизиты",
    "ExchangePlan": "Планы обмена",
    "FilterCriterion": "Критерии отбора",
    "EventSubscription": "Подписки на события",
    "ScheduledJob": "Регламентные задания",
    "FunctionalOption": "Функциональные опции",
    "FunctionalOptionsParameter": "Параметры функциональных опций",
    "DefinedType": "Определяемые типы",
    "SettingsStorage": "Хранилища настроек",
    "CommonCommand": "Общие команды",
    "CommandGroup": "Группы команд",
    "CommonForm": "Общие формы",
    "CommonTemplate": "Общие макеты",
    "CommonPicture": "Общие картинки",
    "WebService": "Web-сервисы",
    "HTTPService": "HTTP-сервисы",
    "WSReference": "WS-ссылки",
    "StyleItem": "Элементы стиля",
    "Language": "Языки",
    "XDTOPackage": "XDTO-пакеты",
    "IntegrationService": "Сервисы интеграции",
    "Constant": "Константы",
    "Catalog": "Справочники",
    "Document": "Документы",
    "DocumentJournal": "Журналы документов",
    "DocumentNumerator": "Нумераторы документов",
    "Sequence": "Последовательности",
    "Enum": "Перечисления",
    "Report": "Отчёты",
    "DataProcessor": "Обработки",
    "ChartOfCharacteristicTypes": "Планы видов характеристик",
    "InformationRegister": "Регистры сведений",
    "AccumulationRegister": "Регистры накопления",
    "AccountingRegister": "Регистры бухгалтерии",
    "CalculationRegister": "Регистры расчёта",
    "BusinessProcess": "Бизнес-процессы",
    "Task": "Задачи",
}

OBJECT_TYPE_ORDER: list[str] = [
    "Subsystem",
    "CommonModule",
    "SessionParameter",
    "Role",
    "CommonAttribute",
    "ExchangePlan",
    "FilterCriterion",
    "EventSubscription",
    "ScheduledJob",
    "FunctionalOption",
    "FunctionalOptionsParameter",
    "DefinedType",
    "SettingsStorage",
    "CommonCommand",
    "CommandGroup",
    "CommonForm",
    "CommonTemplate",
    "CommonPicture",
    "WebService",
    "HTTPService",
    "WSReference",
    "StyleItem",
    "Language",
    "XDTOPackage",
    "IntegrationService",
    "Constant",
    "Catalog",
    "Document",
    "DocumentJournal",
    "DocumentNumerator",
    "Sequence",
    "Enum",
    "Report",
    "DataProcessor",
    "ChartOfCharacteristicTypes",
    "InformationRegister",
    "AccumulationRegister",
    "AccountingRegister",
    "CalculationRegister",
    "BusinessProcess",
    "Task",
]

SEPARATION_MODE_LABELS: dict[str, str] = {
    "DontUse": "Не использовать",
    "Independent": "Независимо",
    "Shared": "Общий",
    "Auto": "Авто",
}


@dataclass(frozen=True)
class MetadataObjectView:
    object_type: str
    name: str
    synonym: str | None
    auxiliary_data_area: str | None
    main_data_area: str | None


@dataclass(frozen=True)
class ConfigurationTreeData:
    configuration_name: str
    configuration_synonym: str | None
    version: str
    metadata_objects: list[MetadataObjectView]


def build_configuration_tree_data(
    version_info: dict[str, Any],
    metadata_rows: list[dict[str, Any]],
) -> ConfigurationTreeData:
    """Формирует данные для дерева метаданных из результатов запроса к БД."""
    metadata_objects = [
        MetadataObjectView(
            object_type=row["object_type"],
            name=row["name"],
            synonym=row["synonym"],
            auxiliary_data_area=row["auxiliary_data_area"],
            main_data_area=row["main_data_area"],
        )
        for row in metadata_rows
    ]
    return ConfigurationTreeData(
        configuration_name=version_info["configuration_name"],
        configuration_synonym=version_info["configuration_synonym"],
        version=version_info["version"],
        metadata_objects=metadata_objects,
    )


def group_metadata_by_type(
    metadata_objects: list[MetadataObjectView],
) -> list[tuple[str, list[MetadataObjectView]]]:
    """Группирует объекты метаданных по типу в порядке, как древа в 1С."""
    grouped: dict[str, list[MetadataObjectView]] = {}
    for metadata_object in metadata_objects:
        grouped.setdefault(metadata_object.object_type, []).append(metadata_object)

    for objects in grouped.values():
        objects.sort(key=lambda item: item.name.casefold())

    ordered_types = [
        object_type
        for object_type in OBJECT_TYPE_ORDER
        if object_type in grouped
    ]
    remaining_types = sorted(
        object_type
        for object_type in grouped
        if object_type not in OBJECT_TYPE_ORDER
    )
    return [
        (object_type, grouped[object_type])
        for object_type in ordered_types + remaining_types
    ]


def format_object_type_label(object_type: str) -> str:
    return OBJECT_TYPE_LABELS.get(object_type, object_type)


def format_separation_mode(value: str | None) -> str:
    if value is None:
        return "—"
    return SEPARATION_MODE_LABELS.get(value, value)


def format_metadata_object_label(metadata_object: MetadataObjectView) -> str:
    """Формирует подпись листа дерева с режимами разделения."""
    title = metadata_object.name
    if metadata_object.synonym:
        title = f"{metadata_object.name} ({metadata_object.synonym})"

    if (
        metadata_object.auxiliary_data_area is None
        and metadata_object.main_data_area is None
    ):
        return f"{title} [dim]— разделение не предусмотрено[/dim]"

    auxiliary_label = format_separation_mode(metadata_object.auxiliary_data_area)
    main_label = format_separation_mode(metadata_object.main_data_area)
    return (
        f"{title} "
        f"[yellow]Всп.: {auxiliary_label}[/yellow] | "
        f"[green]Осн.: {main_label}[/green]"
    )


def render_configuration_tree(tree_data: ConfigurationTreeData, console: Console | None = None) -> None:
    """Выводит дерево метаданных конфига с режимами разделения."""
    output = console or Console()

    root_label = f"[bold]{tree_data.configuration_name}[/bold]"
    if tree_data.configuration_synonym:
        root_label += f" ({tree_data.configuration_synonym})"
    root_label += f" [dim]v{tree_data.version}[/dim]"

    tree = Tree(root_label)
    grouped_metadata = group_metadata_by_type(tree_data.metadata_objects)

    for object_type, metadata_objects in grouped_metadata:
        type_label = format_object_type_label(object_type)
        type_branch = tree.add(f"[cyan]{type_label}[/cyan] [dim]({len(metadata_objects)})[/dim]")
        for metadata_object in metadata_objects:
            type_branch.add(format_metadata_object_label(metadata_object))

    output.print(tree)
    output.print(
        "[dim]Всп. — ОбластьДанныхВспомогательныеДанные, "
        "Осн. — ОбластьДанныхОсновныеДанные[/dim]"
    )
