CREATE TABLE IF NOT EXISTS configurations (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    synonym VARCHAR(255),
    default_download_path VARCHAR(500),
    UNIQUE KEY uq_configurations_name (name)
);

CREATE TABLE IF NOT EXISTS configuration_versions (
    id INT AUTO_INCREMENT PRIMARY KEY,
    configuration_id INT NOT NULL,
    version VARCHAR(100) NOT NULL,
    UNIQUE KEY uq_configuration_versions_config_version (configuration_id, version),
    INDEX idx_configuration_versions_configuration_id (configuration_id),
    CONSTRAINT fk_configuration_versions_configuration
        FOREIGN KEY (configuration_id)
        REFERENCES configurations(id)
        ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS metadata_objects (
    id INT AUTO_INCREMENT PRIMARY KEY,
    version_id INT NOT NULL,
    object_type VARCHAR(100) NOT NULL,
    name VARCHAR(255) NOT NULL,
    synonym VARCHAR(255),
    object_uuid CHAR(36),
    UNIQUE KEY uq_metadata_objects_version_type_name (version_id, object_type, name),
    INDEX idx_metadata_objects_version_id (version_id),
    CONSTRAINT fk_metadata_objects_version
        FOREIGN KEY (version_id)
        REFERENCES configuration_versions(id)
        ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS data_separation_settings (
    id INT AUTO_INCREMENT PRIMARY KEY,
    metadata_object_id INT NOT NULL,
    auxiliary_data_area VARCHAR(255) NOT NULL,
    main_data_area VARCHAR(255) NOT NULL,
    UNIQUE KEY uq_data_separation_settings_metadata_object (metadata_object_id),
    INDEX idx_data_separation_settings_metadata_object_id (metadata_object_id),
    CONSTRAINT fk_data_separation_settings_metadata_object
        FOREIGN KEY (metadata_object_id)
        REFERENCES metadata_objects(id)
        ON DELETE CASCADE
);
