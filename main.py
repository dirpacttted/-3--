from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

from dbmanager import DatabaseManager
from logger import logger
from metadata_tree import (
    build_configuration_tree_data,
    render_configuration_tree,
)
from mdo_parser import parse_configuration

BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "config.yaml"
DEFAULT_SOURCE_ROOT = BASE_DIR / "SSL" / "src"


def load_config(config_path: Path = CONFIG_FILE) -> dict[str, Any]:
    """Читает и проверяет конфигурационный файл подключения к СУБД."""
    if not config_path.exists():
        raise FileNotFoundError(
            f"Конфигурационный файл не найден: {config_path}. "
            "Создайте его на основе config.example.yaml."
        )

    try:
        with config_path.open("r", encoding="utf-8") as config_file:
            config = yaml.safe_load(config_file)
    except yaml.YAMLError as error:
        raise ValueError(f"Ошибка разбора YAML в {config_path}: {error}") from error

    if not isinstance(config, dict):
        raise ValueError("Конфигурационный файл должен содержать объект YAML верхнего уровня.")

    database_config = config.get("database")
    if not isinstance(database_config, dict):
        raise ValueError("В конфигурации отсутствует секция 'database'.")

    required_keys = ("host", "port", "user", "password", "database")
    missing_keys = [key for key in required_keys if key not in database_config]
    if missing_keys:
        raise ValueError(
            "В секции 'database' отсутствуют обязательные параметры: "
            + ", ".join(missing_keys)
        )

    return config


def resolve_source_root(config: dict[str, Any]) -> Path:
    """Возвращает каталог с исходниками конфигурации 1С."""
    source_config = config.get("source")
    if isinstance(source_config, dict) and source_config.get("path"):
        source_root = Path(str(source_config["path"]))
        if not source_root.is_absolute():
            source_root = BASE_DIR / source_root
        return source_root.resolve()

    return DEFAULT_SOURCE_ROOT.resolve()


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Загрузка конфигурации 1С из каталога EDT и отображение "
            "дерева метаданных с режимами разделения."
        )
    )
    parser.add_argument(
        "--display-only",
        action="store_true",
        help="Только вывести дерево метаданных из базы данных без повторного парсинга.",
    )
    parser.add_argument(
        "--configuration",
        metavar="NAME",
        help="Имя конфигурации для режима --display-only.",
    )
    parser.add_argument(
        "--version",
        metavar="VERSION",
        help="Номер версии конфигурации для режима --display-only (по умолчанию — последняя).",
    )
    parser.add_argument(
        "--version-id",
        type=int,
        metavar="ID",
        help="Идентификатор версии конфигурации для режима --display-only.",
    )
    parser.add_argument(
        "--no-display",
        action="store_true",
        help="Не выводить дерево метаданных после загрузки конфигурации.",
    )
    return parser


def display_configuration_tree(db: DatabaseManager, version_id: int) -> None:
    """Загружает данные из БД и выводит дерево метаданных конфигурации."""
    version_info = db.get_version_display_info(version_id)
    metadata_rows = db.get_metadata_with_separation(version_id)
    tree_data = build_configuration_tree_data(version_info, metadata_rows)

    logger.info(
        "Дерево метаданных: %s v%s (%s объектов)",
        tree_data.configuration_name,
        tree_data.version,
        len(tree_data.metadata_objects),
    )
    render_configuration_tree(tree_data)


def resolve_display_version_id(db: DatabaseManager, args: argparse.Namespace) -> int:
    """Определяет id версии конфигурации для режима отображения."""
    if args.version_id is not None:
        db.get_version_display_info(args.version_id)
        return args.version_id

    if not args.configuration:
        raise ValueError(
            "Для режима --display-only укажите --version-id или --configuration."
        )

    version_id = db.find_version_id(args.configuration, args.version)
    if version_id is None:
        if args.version:
            raise ValueError(
                f"Версия '{args.version}' конфигурации '{args.configuration}' не найдена."
            )
        raise ValueError(f"Конфигурация '{args.configuration}' не найдена в базе данных.")

    return version_id


def main() -> int:
    """Точка входа приложения."""
    load_dotenv(dotenv_path=BASE_DIR / ".env")
    args = build_argument_parser().parse_args()
    db = DatabaseManager(logger)

    try:
        config = load_config()
        database_config = config["database"]

        db.connect(
            host=database_config["host"],
            port=int(database_config["port"]),
            user=database_config["user"],
            password=database_config["password"],
            database=database_config["database"],
        )
        db.check_database_structure()

        if args.display_only:
            version_id = resolve_display_version_id(db, args)
            display_configuration_tree(db, version_id)
            logger.info("Работа завершена")
            return 0

        source_root = resolve_source_root(config)
        if not source_root.exists():
            raise FileNotFoundError(
                f"Каталог с исходниками конфигурации 1С не найден: {source_root}"
            )

        logger.info("Парсинг конфигурации из %s", source_root)
        parsed_configuration = parse_configuration(source_root)

        configuration_id = db.get_or_create_configuration(
            name=parsed_configuration.configuration.name,
            synonym=parsed_configuration.configuration.synonym,
            default_download_path=str(source_root),
        )
        version_id = db.get_or_create_configuration_version(
            configuration_id=configuration_id,
            version=parsed_configuration.configuration.version,
        )

        metadata_count, separation_count = db.save_parsed_configuration(
            version_id=version_id,
            metadata_objects=parsed_configuration.metadata_objects,
            separation_settings=parsed_configuration.separation_settings,
        )

        logger.info(
            "Данные сохранены: конфигурация id=%s, версия id=%s",
            configuration_id,
            version_id,
        )
        logger.info("Объектов метаданных: %s", metadata_count)
        logger.info("Настроек разделения: %s", separation_count)

        if not args.no_display:
            display_configuration_tree(db, version_id)

        logger.info("Работа завершена")
        return 0

    except (FileNotFoundError, ValueError, ConnectionError, RuntimeError) as error:
        logger.error("%s", error)
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
