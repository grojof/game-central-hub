# Spec Delta

## Purpose

Define dónde vive la configuración del panel (`config.yaml`), cómo la localizan todos sus
componentes y cómo se lee y se escribe sin perder ni corromper datos.

## ADDED Requirements

### Requirement: Ubicación única de la configuración
El panel SHALL usar un único archivo de configuración: el indicado por la variable de entorno
`GAMEHUB_CONFIG` si está definida y no vacía, o `config.yaml` en la carpeta de la aplicación en
caso contrario. La ruta SHALL resolverse a absoluta una vez al arrancar.

#### Scenario: Sin variable de entorno
- **GIVEN** `GAMEHUB_CONFIG` no está definida
- **WHEN** el panel arranca
- **THEN** lee `config.yaml` de la carpeta de la aplicación

#### Scenario: Con variable de entorno
- **GIVEN** `GAMEHUB_CONFIG` apunta a un archivo de configuración válido fuera de la carpeta de la aplicación
- **WHEN** el panel arranca
- **THEN** usa los valores de ese archivo
- **AND** no lee ni modifica el `config.yaml` de la carpeta de la aplicación

#### Scenario: El registro indica qué archivo se usa
- **WHEN** el panel arranca
- **THEN** su registro de arranque indica la ruta absoluta del archivo de configuración en uso

### Requirement: Todos los componentes usan la misma configuración
El servidor web, su lanzador, la página Ajustes, la persistencia de la ruta de SteamCMD y la CLI
de administración (`manage.py`) SHALL leer y escribir exactamente el archivo resuelto según
"Ubicación única de la configuración".

#### Scenario: Guardar Ajustes con configuración inyectada
- **GIVEN** `GAMEHUB_CONFIG` apunta a un archivo temporal
- **WHEN** un administrador guarda la página Ajustes
- **THEN** el cambio queda en ese archivo temporal
- **AND** el `config.yaml` de la carpeta de la aplicación no cambia

#### Scenario: Instalar SteamCMD con configuración inyectada
- **GIVEN** `GAMEHUB_CONFIG` apunta a un archivo temporal
- **WHEN** la instalación de SteamCMD desde el panel termina bien y se guarda su ruta
- **THEN** la ruta queda en ese archivo temporal y en ningún otro

#### Scenario: La CLI respeta la configuración inyectada
- **GIVEN** `GAMEHUB_CONFIG` apunta a un archivo temporal
- **WHEN** se ejecuta `manage.py secure`
- **THEN** la nueva `secret_key` se escribe en ese archivo temporal

#### Scenario: El lanzador respeta la configuración inyectada
- **GIVEN** `GAMEHUB_CONFIG` apunta a un archivo con `app.port` distinto del de la carpeta de la aplicación
- **WHEN** se arranca el panel con el lanzador sin indicar puerto
- **THEN** escucha en el puerto de ese archivo

### Requirement: Arranque con configuración ausente o inválida
Si el archivo de configuración no existe, no se puede leer o no es YAML válido, el panel y la CLI
SHALL negarse a arrancar con un mensaje que indique la ruta, qué ocurre y qué hacer, y SHALL
terminar con código distinto de cero, sin traza de error como único mensaje.

#### Scenario: Archivo inexistente
- **GIVEN** la ruta resuelta no existe
- **WHEN** el panel arranca
- **THEN** termina con código distinto de cero
- **AND** el mensaje indica la ruta buscada y que se cree el archivo o se corrija `GAMEHUB_CONFIG`

#### Scenario: YAML inválido
- **GIVEN** el archivo existe pero su contenido no es YAML válido
- **WHEN** el panel o `manage.py` arrancan
- **THEN** terminan con código distinto de cero
- **AND** el mensaje indica la ruta y la línea del error

#### Scenario: Contenido que no es un mapa
- **GIVEN** el archivo es YAML válido pero vacío o con una lista en la raíz
- **WHEN** el panel arranca
- **THEN** termina con código distinto de cero con un mensaje que indica que el archivo no tiene el formato esperado

### Requirement: Escritura segura de la configuración
Cada escritura del archivo de configuración SHALL ser atómica: el archivo queda con el contenido
anterior completo o con el nuevo completo, nunca a medias. Si la escritura falla, el contenido
anterior SHALL conservarse y la acción que la pidió SHALL informar del fallo al usuario.

#### Scenario: Fallo al escribir
- **GIVEN** la escritura del archivo nuevo falla (por ejemplo, disco lleno o sin permiso)
- **WHEN** un administrador guarda la página Ajustes
- **THEN** el archivo de configuración conserva íntegro su contenido anterior
- **AND** la página informa de que no se pudo guardar y de qué comprobar, en lugar de confirmar el guardado

#### Scenario: Sin archivos temporales residuales
- **WHEN** una escritura termina, con éxito o con fallo
- **THEN** no queda ningún archivo temporal junto al archivo de configuración

### Requirement: Conservación de claves no gestionadas
Guardar la configuración desde cualquier componente SHALL conservar las claves y valores que ese
componente no modifica, incluidas claves desconocidas para el panel.

#### Scenario: Claves ajenas conservadas
- **GIVEN** el archivo contiene una clave que el panel no conoce
- **WHEN** un administrador guarda la página Ajustes
- **THEN** la clave desconocida y su valor siguen en el archivo
