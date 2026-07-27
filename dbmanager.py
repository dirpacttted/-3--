from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import mysql.connector
from mysql.connector import Error as MySQLError
from mysql.connector.connection import MySQLConnection
from mysql.connector.cursor import MySQLCursor

BASE_DIR = Path(__file__).resolve().parent
SCHEMA_FILE = BASE_DIR / "schema.sql"

ColumnSpec = dict[str, Any]
TableSpec = dict[str, Any]

EXPECTED_SCHEMA: dict[str, TableSpec] = {
    "configurations": {
        "columns": {
            "id": {"data_type": "int", "is_nullable": "NO", "column_key": "PRI", "extra": "auto_increment"},
            "name": {"data_type": "varchar", "character_maximum_length": 255, "is_nullable": "NO"},
            "synonym": {"data_type": "varchar", "character_maximum_length": 255, "is_nullable": "YES"},
            "default_download_path": {
                "data_type": "varchar",
                "character_maximum_length": 500,
                "is_nullable": "YES",
            },
        },
        "unique_constraints": {
            "uq_configurations_name": ["name"],
        },
    },
    "configuration_versions": {
        "columns": {
            "id": {"data_type": "int", "is_nullable": "NO", "column_key": "PRI", "extra": "auto_increment"},
            "configuration_id": {"data_type": "int", "is_nullable": "NO", "column_key": "MUL"},
            "version": {"data_type": "varchar", "character_maximum_length": 100, "is_nullable": "NO"},
        },
        "unique_constraints": {
            "uq_configuration_versions_config_version": ["configuration_id", "version"],
        },
        "foreign_keys": {
            "fk_configuration_versions_configuration": {
                "columns": ["configuration_id"],
                "referenced_table": "configurations",
                "referenced_columns": ["id"],
            },
        },
        "indexes": {
            "idx_configuration_versions_configuration_id": ["configuration_id"],
        },
    },
    "metadata_objects": {
        "columns": {
            "id": {"data_type": "int", "is_nullable": "NO", "column_key": "PRI", "extra": "auto_increment"},
            "version_id": {"data_type": "int", "is_nullable": "NO", "column_key": "MUL"},
            "object_type": {"data_type": "varchar", "character_maximum_length": 100, "is_nullable": "NO"},
            "name": {"data_type": "varchar", "character_maximum_length": 255, "is_nullable": "NO"},
            "synonym": {"data_type": "varchar", "character_maximum_length": 255, "is_nullable": "YES"},
            "object_uuid": {"data_type": "char", "character_maximum_length": 36, "is_nullable": "YES"},
        },
        "unique_constraints": {
            "uq_metadata_objects_version_type_name": ["version_id", "object_type", "name"],
        },
        "foreign_keys": {
            "fk_metadata_objects_version": {
                "columns": ["version_id"],
                "referenced_table": "configuration_versions",
                "referenced_columns": ["id"],
            },
        },
        "indexes": {
            "idx_metadata_objects_version_id": ["version_id"],
        },
    },
    "data_separation_settings": {
        "columns": {
            "id": {"data_type": "int", "is_nullable": "NO", "column_key": "PRI", "extra": "auto_increment"},
            "metadata_object_id": {"data_type": "int", "is_nullable": "NO", "column_key": "MUL"},
            "auxiliary_data_area": {
                "data_type": "varchar",
                "character_maximum_length": 255,
                "is_nullable": "NO",
            },
            "main_data_area": {
                "data_type": "varchar",
                "character_maximum_length": 255,
                "is_nullable": "NO",
            },
        },
        "unique_constraints": {
            "uq_data_separation_settings_metadata_object": ["metadata_object_id"],
        },
        "foreign_keys": {
            "fk_data_separation_settings_metadata_object": {
                "columns": ["metadata_object_id"],
                "referenced_table": "metadata_objects",
                "referenced_columns": ["id"],
            },
        },
        "indexes": {
            "idx_data_separation_settings_metadata_object_id": ["metadata_object_id"],
        },
    },
}


class DatabaseManager:
    """Управление подключением к MySQL и проверкой/восстановлением схемы БД."""

    def __init__(self, logger: Any) -> None:
        self.logger = logger
        self.connection: MySQLConnection | None = None
        self.cursor: MySQLCursor | None = None

    def connect(
        self,
        host: str | None = None,
        port: int | None = None,
        user: str | None = None,
        password: str | None = None,
        database: str | None = None,
    ) -> None:
        """Устанавливает соединение с базой данных."""
        try:
            self.connection = mysql.connector.connect(
                host=host or os.getenv("DATABASE_HOST"),
                port=int(port or os.getenv("DATABASE_PORT", "3306")),
                user=user or os.getenv("DATABASE_USERNAME"),
                password=password or os.getenv("DATABASE_PASSWORD"),
                database=database or os.getenv("DATABASE_NAME"),
            )
            self.cursor = self.connection.cursor()
        except MySQLError as error:
            raise ConnectionError(
                "Не удалось подключиться к базе данных. "
                "Проверьте параметры подключения и доступность сервера СУБД."
            ) from error

        self.logger.info("Подключение к базе данных выполнено")

    def check_database_structure(self) -> None:
        """Сверяет структуру БД с эталоном и создаёт/исправляет расхождения."""
        if not self.cursor or not self.connection:
            raise RuntimeError("Соединение с базой данных не установлено")

        self._ensure_tables_exist()
        for table_name, table_spec in EXPECTED_SCHEMA.items():
            self._repair_columns(table_name, table_spec["columns"])
            self._repair_unique_constraints(table_name, table_spec.get("unique_constraints", {}))
            self._repair_foreign_keys(table_name, table_spec.get("foreign_keys", {}))
            self._repair_indexes(table_name, table_spec.get("indexes", {}))

        self.connection.commit()
        self.logger.info("Структура базы данных соответствует эталону")

    def insert_configuration(self, configuration_data: tuple[str, str | None, str | None]) -> None:
        """Сохраняет запись конфигурации в таблице configurations."""
        if not self.cursor or not self.connection:
            raise RuntimeError("Соединение с базой данных не установлено")

        insert_query = """
            INSERT INTO configurations (name, synonym, default_download_path)
            VALUES (%s, %s, %s)
        """
        self.cursor.execute(insert_query, configuration_data)
        self.connection.commit()
        self.logger.info(f"Конфигурация '{configuration_data[0]}' сохранена")

    def get_or_create_configuration(
        self,
        name: str,
        synonym: str | None,
        default_download_path: str | None,
    ) -> int:
        """Возвращает идентификатор конфигурации, создавая запись при необходимости."""
        if not self.cursor or not self.connection:
            raise RuntimeError("Соединение с базой данных не установлено")

        self.cursor.execute(
            "SELECT id FROM configurations WHERE name = %s",
            (name,),
        )
        row = self.cursor.fetchone()
        if row:
            configuration_id = int(row[0])
            self.cursor.execute(
                """
                UPDATE configurations
                SET synonym = %s, default_download_path = %s
                WHERE id = %s
                """,
                (synonym, default_download_path, configuration_id),
            )
            return configuration_id

        self.cursor.execute(
            """
            INSERT INTO configurations (name, synonym, default_download_path)
            VALUES (%s, %s, %s)
            """,
            (name, synonym, default_download_path),
        )
        return int(self.cursor.lastrowid)

    def get_or_create_configuration_version(self, configuration_id: int, version: str) -> int:
        """Возвращает идентификатор версии конфигурации, создавая запись при необходимости."""
        if not self.cursor or not self.connection:
            raise RuntimeError("Соединение с базой данных не установлено")

        self.cursor.execute(
            """
            SELECT id FROM configuration_versions
            WHERE configuration_id = %s AND version = %s
            """,
            (configuration_id, version),
        )
        row = self.cursor.fetchone()
        if row:
            return int(row[0])

        self.cursor.execute(
            """
            INSERT INTO configuration_versions (configuration_id, version)
            VALUES (%s, %s)
            """,
            (configuration_id, version),
        )
        return int(self.cursor.lastrowid)

    def clear_version_data(self, version_id: int) -> None:
        """Удаляет объекты метаданных версии вместе с настройками разделения."""
        if not self.cursor or not self.connection:
            raise RuntimeError("Соединение с базой данных не установлено")

        self.cursor.execute(
            "DELETE FROM metadata_objects WHERE version_id = %s",
            (version_id,),
        )

    def get_version_display_info(self, version_id: int) -> dict[str, Any]:
        """Возвращает сведения о конфигурации и версии для отображения в интерфейсе."""
        if not self.cursor:
            raise RuntimeError("Соединение с базой данных не установлено")

        self.cursor.execute(
            """
            SELECT c.name, c.synonym, cv.version, c.id, cv.id
            FROM configuration_versions cv
            JOIN configurations c ON c.id = cv.configuration_id
            WHERE cv.id = %s
            """,
            (version_id,),
        )
        row = self.cursor.fetchone()
        if row is None:
            raise ValueError(f"Версия конфигурации с id={version_id} не найдена")

        return {
            "configuration_name": row[0],
            "configuration_synonym": row[1],
            "version": row[2],
            "configuration_id": int(row[3]),
            "version_id": int(row[4]),
        }

    def find_version_id(
        self,
        configuration_name: str,
        version: str | None = None,
    ) -> int | None:
        """Находит id версии конфигурации по имени и, опционально, номеру версии."""
        if not self.cursor:
            raise RuntimeError("Соединение с базой данных не установлено")

        if version is not None:
            self.cursor.execute(
                """
                SELECT cv.id
                FROM configuration_versions cv
                JOIN configurations c ON c.id = cv.configuration_id
                WHERE c.name = %s AND cv.version = %s
                """,
                (configuration_name, version),
            )
        else:
            self.cursor.execute(
                """
                SELECT cv.id
                FROM configuration_versions cv
                JOIN configurations c ON c.id = cv.configuration_id
                WHERE c.name = %s
                ORDER BY cv.id DESC
                LIMIT 1
                """,
                (configuration_name,),
            )

        row = self.cursor.fetchone()
        return int(row[0]) if row else None

    def get_metadata_with_separation(self, version_id: int) -> list[dict[str, Any]]:
        """Возвращает объекты метаданных версии вместе с настройками разделения."""
        if not self.cursor:
            raise RuntimeError("Соединение с базой данных не установлено")

        self.cursor.execute(
            """
            SELECT
                mo.object_type,
                mo.name,
                mo.synonym,
                dss.auxiliary_data_area,
                dss.main_data_area
            FROM metadata_objects mo
            LEFT JOIN data_separation_settings dss
                ON dss.metadata_object_id = mo.id
            WHERE mo.version_id = %s
            ORDER BY mo.object_type, mo.name
            """,
            (version_id,),
        )

        return [
            {
                "object_type": row[0],
                "name": row[1],
                "synonym": row[2],
                "auxiliary_data_area": row[3],
                "main_data_area": row[4],
            }
            for row in self.cursor.fetchall()
        ]

    def save_parsed_configuration(
        self,
        version_id: int,
        metadata_objects: list[Any],
        separation_settings: dict[str, tuple[str, str]],
    ) -> tuple[int, int]:
        """Сохраняет объекты метаданных и настройки разделения для версии конфигурации."""
        if not self.cursor or not self.connection:
            raise RuntimeError("Соединение с базой данных не установлено")

        self.clear_version_data(version_id)

        metadata_insert_query = """
            INSERT INTO metadata_objects
                (version_id, object_type, name, synonym, object_uuid)
            VALUES (%s, %s, %s, %s, %s)
        """
        separation_insert_query = """
            INSERT INTO data_separation_settings
                (metadata_object_id, auxiliary_data_area, main_data_area)
            VALUES (%s, %s, %s)
        """

        metadata_count = 0
        separation_count = 0
        reference_to_metadata_id: dict[str, int] = {}

        for metadata_object in metadata_objects:
            self.cursor.execute(
                metadata_insert_query,
                (
                    version_id,
                    metadata_object.object_type,
                    metadata_object.name,
                    metadata_object.synonym,
                    metadata_object.object_uuid,
                ),
            )
            metadata_count += 1
            reference_to_metadata_id[metadata_object.reference] = int(self.cursor.lastrowid)

        for reference, (auxiliary_value, main_value) in separation_settings.items():
            metadata_object_id = reference_to_metadata_id.get(reference)
            if metadata_object_id is None:
                continue

            self.cursor.execute(
                separation_insert_query,
                (metadata_object_id, auxiliary_value, main_value),
            )
            separation_count += 1

        self.connection.commit()
        return metadata_count, separation_count

    def close(self) -> None:
        """Закрывает курсор и соединение с базой данных."""
        if self.cursor:
            self.cursor.close()
            self.cursor = None
        if self.connection:
            self.connection.close()
            self.connection = None
            self.logger.info("Соединение с базой данных закрыто")

    def _ensure_tables_exist(self) -> None:
        """Создаёт отсутствующие таблицы по скрипту schema.sql."""
        if not self.cursor:
            raise RuntimeError("Соединение с базой данных не установлено")

        missing_tables = [
            table_name
            for table_name in EXPECTED_SCHEMA
            if not self._table_exists(table_name)
        ]
        if not missing_tables:
            return

        self.logger.info(
            "Создание отсутствующих таблиц: %s",
            ", ".join(missing_tables),
        )
        self._execute_schema_script()
        if self.connection:
            self.connection.commit()

    def _execute_schema_script(self) -> None:
        """Выполняет DDL из schema.sql."""
        if not self.cursor:
            raise RuntimeError("Соединение с базой данных не установлено")

        if not SCHEMA_FILE.exists():
            raise FileNotFoundError(f"Файл схемы не найден: {SCHEMA_FILE}")

        sql_script = SCHEMA_FILE.read_text(encoding="utf-8")
        for command in sql_script.split(";"):
            statement = command.strip()
            if statement:
                self.cursor.execute(statement)

    def _table_exists(self, table_name: str) -> bool:
        if not self.cursor:
            return False

        self.cursor.execute(
            """
            SELECT COUNT(*)
            FROM information_schema.tables
            WHERE table_schema = DATABASE()
              AND table_name = %s
            """,
            (table_name,),
        )
        result = self.cursor.fetchone()
        return bool(result and result[0])

    def _get_existing_columns(self, table_name: str) -> dict[str, dict[str, Any]]:
        if not self.cursor:
            return {}

        self.cursor.execute(
            """
            SELECT column_name, data_type, character_maximum_length,
                   is_nullable, column_key, extra
            FROM information_schema.columns
            WHERE table_schema = DATABASE()
              AND table_name = %s
            ORDER BY ordinal_position
            """,
            (table_name,),
        )
        columns: dict[str, dict[str, Any]] = {}
        for row in self.cursor.fetchall():
            columns[row[0]] = {
                "data_type": row[1],
                "character_maximum_length": row[2],
                "is_nullable": row[3],
                "column_key": row[4],
                "extra": row[5] or "",
            }
        return columns

    def _repair_columns(self, table_name: str, expected_columns: dict[str, ColumnSpec]) -> None:
        if not self.cursor:
            raise RuntimeError("Соединение с базой данных не установлено")

        existing_columns = self._get_existing_columns(table_name)

        for column_name, column_spec in expected_columns.items():
            if column_name not in existing_columns:
                self.logger.info(
                    "Добавление столбца %s.%s",
                    table_name,
                    column_name,
                )
                self.cursor.execute(
                    f"ALTER TABLE `{table_name}` ADD COLUMN "
                    f"{self._build_column_definition(column_name, column_spec)}"
                )
                continue

            if not self._column_matches(column_spec, existing_columns[column_name]):
                self.logger.info(
                    "Исправление столбца %s.%s",
                    table_name,
                    column_name,
                )
                self.cursor.execute(
                    f"ALTER TABLE `{table_name}` MODIFY COLUMN "
                    f"{self._build_column_definition(column_name, column_spec)}"
                )

    def _column_matches(self, expected: ColumnSpec, actual: dict[str, Any]) -> bool:
        if expected["data_type"] != actual["data_type"]:
            return False
        if expected.get("is_nullable") != actual["is_nullable"]:
            return False

        expected_length = expected.get("character_maximum_length")
        if expected_length is not None and expected_length != actual["character_maximum_length"]:
            return False

        expected_key = expected.get("column_key", "")
        if expected_key and actual["column_key"] != expected_key:
            return False

        expected_extra = expected.get("extra", "")
        if expected_extra and expected_extra not in actual["extra"]:
            return False

        return True

    def _build_column_definition(self, column_name: str, column_spec: ColumnSpec) -> str:
        data_type = column_spec["data_type"]
        if data_type in {"varchar", "char"}:
            length = column_spec["character_maximum_length"]
            sql_type = f"{data_type.upper()}({length})"
        else:
            sql_type = data_type.upper()

        nullable = "NULL" if column_spec.get("is_nullable") == "YES" else "NOT NULL"
        extra = column_spec.get("extra", "")
        extra_sql = f" {extra.upper()}" if extra else ""

        if column_spec.get("column_key") == "PRI":
            return f"`{column_name}` {sql_type} {nullable}{extra_sql} PRIMARY KEY"

        return f"`{column_name}` {sql_type} {nullable}{extra_sql}"

    def _repair_unique_constraints(
        self,
        table_name: str,
        expected_constraints: dict[str, list[str]],
    ) -> None:
        if not self.cursor:
            raise RuntimeError("Соединение с базой данных не установлено")

        existing_constraints = self._get_existing_unique_constraints(table_name)
        for constraint_name, columns in expected_constraints.items():
            if self._unique_constraint_exists(existing_constraints, columns):
                continue

            columns_sql = ", ".join(f"`{column}`" for column in columns)
            self.logger.info(
                "Добавление UNIQUE-ограничения %s на %s(%s)",
                constraint_name,
                table_name,
                ", ".join(columns),
            )
            self.cursor.execute(
                f"ALTER TABLE `{table_name}` "
                f"ADD CONSTRAINT `{constraint_name}` UNIQUE ({columns_sql})"
            )

    def _get_existing_unique_constraints(self, table_name: str) -> list[list[str]]:
        if not self.cursor:
            return []

        self.cursor.execute(
            """
            SELECT tc.constraint_name, kcu.column_name, kcu.ordinal_position
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
              ON tc.constraint_name = kcu.constraint_name
             AND tc.table_schema = kcu.table_schema
             AND tc.table_name = kcu.table_name
            WHERE tc.table_schema = DATABASE()
              AND tc.table_name = %s
              AND tc.constraint_type = 'UNIQUE'
            ORDER BY tc.constraint_name, kcu.ordinal_position
            """,
            (table_name,),
        )

        grouped: dict[str, list[str]] = {}
        for constraint_name, column_name, _ in self.cursor.fetchall():
            grouped.setdefault(constraint_name, []).append(column_name)
        return list(grouped.values())

    def _unique_constraint_exists(
        self,
        existing_constraints: list[list[str]],
        expected_columns: list[str],
    ) -> bool:
        return expected_columns in existing_constraints

    def _repair_foreign_keys(
        self,
        table_name: str,
        expected_foreign_keys: dict[str, dict[str, Any]],
    ) -> None:
        if not self.cursor:
            raise RuntimeError("Соединение с базой данных не установлено")

        existing_foreign_keys = self._get_existing_foreign_keys(table_name)
        for constraint_name, fk_spec in expected_foreign_keys.items():
            if constraint_name in existing_foreign_keys:
                continue

            columns_sql = ", ".join(f"`{column}`" for column in fk_spec["columns"])
            referenced_columns_sql = ", ".join(
                f"`{column}`" for column in fk_spec["referenced_columns"]
            )
            self.logger.info(
                "Добавление внешнего ключа %s для %s",
                constraint_name,
                table_name,
            )
            self.cursor.execute(
                f"ALTER TABLE `{table_name}` "
                f"ADD CONSTRAINT `{constraint_name}` "
                f"FOREIGN KEY ({columns_sql}) "
                f"REFERENCES `{fk_spec['referenced_table']}` ({referenced_columns_sql}) "
                f"ON DELETE CASCADE"
            )

    def _get_existing_foreign_keys(self, table_name: str) -> set[str]:
        if not self.cursor:
            return set()

        self.cursor.execute(
            """
            SELECT constraint_name
            FROM information_schema.table_constraints
            WHERE table_schema = DATABASE()
              AND table_name = %s
              AND constraint_type = 'FOREIGN KEY'
            """,
            (table_name,),
        )
        return {row[0] for row in self.cursor.fetchall()}

    def _repair_indexes(self, table_name: str, expected_indexes: dict[str, list[str]]) -> None:
        if not self.cursor:
            raise RuntimeError("Соединение с базой данных не установлено")

        existing_indexes = self._get_existing_indexes(table_name)
        indexed_column_sets = self._get_indexed_column_sets(table_name)
        for index_name, columns in expected_indexes.items():
            if index_name in existing_indexes or columns in indexed_column_sets:
                continue

            columns_sql = ", ".join(f"`{column}`" for column in columns)
            self.logger.info(
                "Добавление индекса %s на %s(%s)",
                index_name,
                table_name,
                ", ".join(columns),
            )
            self.cursor.execute(
                f"CREATE INDEX `{index_name}` ON `{table_name}` ({columns_sql})"
            )

    def _get_indexed_column_sets(self, table_name: str) -> list[list[str]]:
        if not self.cursor:
            return []

        self.cursor.execute(
            """
            SELECT index_name, column_name, seq_in_index
            FROM information_schema.statistics
            WHERE table_schema = DATABASE()
              AND table_name = %s
              AND index_name != 'PRIMARY'
            ORDER BY index_name, seq_in_index
            """,
            (table_name,),
        )

        grouped: dict[str, list[str]] = {}
        for index_name, column_name, _ in self.cursor.fetchall():
            grouped.setdefault(index_name, []).append(column_name)
        return list(grouped.values())

    def _get_existing_indexes(self, table_name: str) -> set[str]:
        if not self.cursor:
            return set()

        self.cursor.execute(
            """
            SELECT index_name
            FROM information_schema.statistics
            WHERE table_schema = DATABASE()
              AND table_name = %s
              AND index_name != 'PRIMARY'
            GROUP BY index_name
            """,
            (table_name,),
        )
        return {row[0] for row in self.cursor.fetchall()}
