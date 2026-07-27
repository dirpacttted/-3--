from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from logger import logger

METADATA_REFERENCE_PATTERN = re.compile(r"^([A-Z][A-Za-z0-9]*)\.(.+)$")

TYPE_TO_FOLDER: dict[str, str] = {
    "AccumulationRegister": "AccumulationRegisters",
    "AccountingRegister": "AccountingRegisters",
    "BusinessProcess": "BusinessProcesses",
    "CalculationRegister": "CalculationRegisters",
    "Catalog": "Catalogs",
    "ChartOfCharacteristicTypes": "ChartsOfCharacteristicTypes",
    "CommandGroup": "CommandGroups",
    "CommonAttribute": "CommonAttributes",
    "CommonCommand": "CommonCommands",
    "CommonForm": "CommonForms",
    "CommonModule": "CommonModules",
    "CommonPicture": "CommonPictures",
    "CommonTemplate": "CommonTemplates",
    "Constant": "Constants",
    "DataProcessor": "DataProcessors",
    "DefinedType": "DefinedTypes",
    "Document": "Documents",
    "DocumentJournal": "DocumentJournals",
    "DocumentNumerator": "DocumentNumerators",
    "Enum": "Enums",
    "EventSubscription": "EventSubscriptions",
    "ExchangePlan": "ExchangePlans",
    "FilterCriterion": "FilterCriteria",
    "FunctionalOption": "FunctionalOptions",
    "FunctionalOptionsParameter": "FunctionalOptionsParameters",
    "HTTPService": "HTTPServices",
    "InformationRegister": "InformationRegisters",
    "IntegrationService": "IntegrationServices",
    "Language": "Languages",
    "Report": "Reports",
    "Role": "Roles",
    "ScheduledJob": "ScheduledJobs",
    "Sequence": "Sequences",
    "SessionParameter": "SessionParameters",
    "SettingsStorage": "SettingsStorages",
    "StyleItem": "StyleItems",
    "Subsystem": "Subsystems",
    "Task": "Tasks",
    "WebService": "WebServices",
    "WSReference": "WSReferences",
    "XDTOPackage": "XDTOPackages",
}

AUXILIARY_ATTRIBUTE = (
    "CommonAttributes/ОбластьДанныхВспомогательныеДанные/"
    "ОбластьДанныхВспомогательныеДанные.mdo"
)
MAIN_ATTRIBUTE = (
    "CommonAttributes/ОбластьДанныхОсновныеДанные/"
    "ОбластьДанныхОсновныеДанные.mdo"
)

EXCLUDED_REFERENCE_TAGS = frozenset(
    {
        "defaultLanguage",
        "defaultRoles",
        "containedObjects",
    }
)


@dataclass
class ConfigurationInfo:
    name: str
    synonym: str | None
    version: str
    object_uuid: str


@dataclass
class MetadataObject:
    reference: str
    object_type: str
    name: str
    synonym: str | None
    object_uuid: str


@dataclass
class ParsedConfiguration:
    configuration: ConfigurationInfo
    metadata_objects: list[MetadataObject] = field(default_factory=list)
    separation_settings: dict[str, tuple[str, str]] = field(default_factory=dict)


def parse_configuration(source_root: Path) -> ParsedConfiguration:
    """Парсит конфигурацию 1С из каталога EDT и возвращает структурированные данные."""
    configuration_mdo = source_root / "Configuration" / "Configuration.mdo"
    if not configuration_mdo.exists():
        raise FileNotFoundError(f"Файл конфигурации не найден: {configuration_mdo}")

    configuration_info = _parse_configuration_info(configuration_mdo)
    references = _collect_metadata_references(configuration_mdo)
    separation_settings = _parse_common_attribute_separation(source_root)

    metadata_objects: list[MetadataObject] = []
    missing_files: list[str] = []

    for reference in sorted(references):
        metadata_object = _parse_metadata_object(source_root, reference)
        if metadata_object is None:
            missing_files.append(reference)
            continue
        metadata_objects.append(metadata_object)

    if missing_files:
        logger.warning(
            "Не удалось загрузить %s объектов метаданных (отсутствуют MDO файлы)",
            len(missing_files),
        )
        for reference in missing_files[:10]:
            logger.warning("  - %s", reference)
        if len(missing_files) > 10:
            logger.warning("  ... и ещё %s", len(missing_files) - 10)

    logger.info(
        "Конфигурация '%s' v%s: объектов метаданных %s, с настройками разделения %s",
        configuration_info.name,
        configuration_info.version,
        len(metadata_objects),
        len(separation_settings),
    )

    return ParsedConfiguration(
        configuration=configuration_info,
        metadata_objects=metadata_objects,
        separation_settings=separation_settings,
    )


def _parse_configuration_info(configuration_mdo: Path) -> ConfigurationInfo:
    root = _parse_xml(configuration_mdo)

    name = _find_child_text(root, "name")
    if not name:
        raise ValueError(f"В {configuration_mdo} не найдено имя конфигурации")

    version = _find_child_text(root, "version")
    if not version:
        raise ValueError(f"В {configuration_mdo} не найдена версия конфигурации")

    object_uuid = root.get("uuid")
    if not object_uuid:
        raise ValueError(f"В {configuration_mdo} не найден uuid конфигурации")

    return ConfigurationInfo(
        name=name,
        synonym=_extract_synonym(root),
        version=version,
        object_uuid=object_uuid,
    )


def _collect_metadata_references(configuration_mdo: Path) -> set[str]:
    root = _parse_xml(configuration_mdo)
    references: set[str] = set()

    for child in root:
        if _local_tag_name(child.tag) in EXCLUDED_REFERENCE_TAGS:
            continue

        reference = _normalize_reference(child.text)
        if reference:
            references.add(reference)

    return references


def _parse_common_attribute_separation(source_root: Path) -> dict[str, tuple[str, str]]:
    auxiliary_values = _parse_common_attribute_content(source_root / AUXILIARY_ATTRIBUTE)
    main_values = _parse_common_attribute_content(source_root / MAIN_ATTRIBUTE)

    all_references = set(auxiliary_values) | set(main_values)
    separation_settings: dict[str, tuple[str, str]] = {}

    for reference in all_references:
        separation_settings[reference] = (
            auxiliary_values.get(reference, "DontUse"),
            main_values.get(reference, "DontUse"),
        )

    return separation_settings


def _parse_common_attribute_content(attribute_mdo: Path) -> dict[str, str]:
    if not attribute_mdo.exists():
        raise FileNotFoundError(f"Файл общего реквизита не найден: {attribute_mdo}")

    root = _parse_xml(attribute_mdo)
    content_values: dict[str, str] = {}

    for content in root.findall("content"):
        metadata_reference = _normalize_reference(_find_child_text(content, "metadata"))
        use_value = _find_child_text(content, "use")
        if metadata_reference and use_value:
            content_values[metadata_reference] = use_value

    return content_values


def _parse_metadata_object(source_root: Path, reference: str) -> MetadataObject | None:
    match = METADATA_REFERENCE_PATTERN.match(reference)
    if not match:
        return None

    object_type, object_name = match.group(1), match.group(2)
    object_mdo = _resolve_object_mdo_path(source_root, object_type, object_name)
    if object_mdo is None or not object_mdo.exists():
        logger.debug("MDO файл не найден для %s", reference)
        return None

    root = _parse_xml(object_mdo)
    object_uuid = root.get("uuid")
    if not object_uuid:
        logger.warning("В %s отсутствует uuid", object_mdo)
        return None

    parsed_name = _find_child_text(root, "name") or object_name
    return MetadataObject(
        reference=reference,
        object_type=object_type,
        name=parsed_name,
        synonym=_extract_synonym(root),
        object_uuid=object_uuid,
    )


def _resolve_object_mdo_path(
    source_root: Path,
    object_type: str,
    object_name: str,
) -> Path | None:
    folder_name = TYPE_TO_FOLDER.get(object_type)
    if folder_name is None:
        logger.warning("Неизвестный тип объекта метаданных: %s", object_type)
        return None

    return source_root / folder_name / object_name / f"{object_name}.mdo"


def _parse_xml(file_path: Path) -> ET.Element:
    try:
        return ET.parse(file_path).getroot()
    except ET.ParseError as error:
        raise ValueError(f"Ошибка разбора XML в {file_path}: {error}") from error


def _normalize_reference(value: str | None) -> str | None:
    if not value:
        return None

    reference = value.strip()
    if METADATA_REFERENCE_PATTERN.match(reference):
        return reference
    return None


def _find_child_text(element: ET.Element, tag: str) -> str | None:
    child = element.find(tag)
    if child is None or child.text is None:
        return None
    return child.text.strip()


def _local_tag_name(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", maxsplit=1)[-1]
    return tag


def _extract_synonym(element: ET.Element) -> str | None:
    for synonym in element.findall("synonym"):
        key_element = synonym.find("key")
        value_element = synonym.find("value")
        if value_element is None or not value_element.text:
            continue
        if key_element is not None and key_element.text == "ru":
            return value_element.text.strip()
        if key_element is None:
            return value_element.text.strip()

    for synonym in element.findall("synonym"):
        value_element = synonym.find("value")
        if value_element is not None and value_element.text:
            return value_element.text.strip()

    return None
