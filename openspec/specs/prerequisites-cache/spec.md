# prerequisites-cache Specification

## Purpose

Define how the installer and the deploy tool obtain the third-party files the panel and the games
need: one manifest pins them, every file is verified before use, files are cached for later
installs, and an installation can run without internet.

## Requirements

### Requirement: One manifest pins every third-party file
Every third-party file the installer uses SHALL be listed in one versioned manifest in the
repository, with its version, its official HTTPS download address and its SHA256. The installer
and the deploy tool SHALL NOT download a third-party file that the manifest does not list.

#### Scenario: Manifest entries are complete
- **WHEN** the manifest is checked by the test suite
- **THEN** every downloadable entry has a version, an HTTPS address on its publisher's official host and a 64-character SHA256

#### Scenario: Unlisted file
- **GIVEN** a prerequisite the manifest does not list
- **WHEN** the installer runs
- **THEN** it does not download it

### Requirement: A file is used only when its hash matches
The installer and the deploy tool SHALL compute the SHA256 of every third-party file before using
it, whether it was just downloaded, taken from the cache or brought in a package, and SHALL use it
only when it matches the manifest. A file that does not match SHALL be deleted and SHALL NOT be
run. The error SHALL name the file and say what to do.

#### Scenario: Downloaded file does not match
- **GIVEN** the download of a prerequisite returns content whose SHA256 differs from the manifest
- **WHEN** the installer verifies it
- **THEN** the file is deleted, it is not run, and the error names the file and says to retry and, if it repeats, to report it

#### Scenario: Cached file was altered
- **GIVEN** a file in the cache whose content no longer matches the manifest
- **WHEN** the installer needs that prerequisite
- **THEN** it deletes the cached copy and downloads it again, or, in offline mode, reports it as missing

#### Scenario: Interrupted download
- **GIVEN** a download that stops halfway
- **WHEN** the installer runs again
- **THEN** the partial file is never used and the download starts again

### Requirement: Verified files are cached and reused
Verified files SHALL be kept in the cache under the installation folder and reused by later
installations. A prerequisite SHALL be downloaded again only when the manifest pins a different
version or the cached copy does not match. After a successful installation, cached files that the
current manifest and dependency lock no longer name SHALL be removed.

#### Scenario: Second installation
- **GIVEN** an earlier installation cached every prerequisite
- **WHEN** the installer runs again with the same manifest
- **THEN** nothing is downloaded

#### Scenario: New pinned version
- **GIVEN** the manifest now pins a newer version of a prerequisite than the one cached
- **WHEN** the installer runs and the installation succeeds
- **THEN** the new version is downloaded and verified, and the old cached version is removed

#### Scenario: Installation fails
- **GIVEN** the cache holds the files of the previous version
- **WHEN** the installation fails
- **THEN** no cached file is removed

### Requirement: Everything is obtained before anything changes
The installer SHALL obtain and verify every file it needs, and SHALL prepare the new Python
runtime, before it stops the panel service or changes the installed application. If any file
cannot be obtained, it SHALL stop with an error that lists every missing file and what to do, and
SHALL leave the service and the installed application as they were.

#### Scenario: Download fails during an update
- **GIVEN** the panel service is running and one prerequisite cannot be downloaded
- **WHEN** the installer runs
- **THEN** it exits with an error naming that prerequisite and saying to check the server's internet access or to bring the prerequisites with the deploy tool
- **AND** the service is still running and the installed application is unchanged

### Requirement: Offline installation
With the offline option the installer SHALL NOT use the network. It SHALL take every file from the
cache or from the package it was started from, and SHALL check that all of them are present and
verified before changing anything. If any is missing, it SHALL list all the missing ones in one
error.

#### Scenario: Offline with everything available
- **GIVEN** the cache and the package together hold every verified file
- **WHEN** the installer runs offline
- **THEN** it completes the installation without any network request

#### Scenario: Offline with files missing
- **GIVEN** the Visual C++ installer and two Python packages are in neither the cache nor the package
- **WHEN** the installer runs offline
- **THEN** it exits with one error that lists the three files and says how to bring them with the deploy tool
- **AND** it makes no network request and changes nothing

### Requirement: Files brought in the package are verified and cached
Prerequisites and Python packages that arrive in the installation package SHALL be verified like
any other file and, when they match, copied into the server's cache, so a later installation does
not need them again.

#### Scenario: Package with prerequisites
- **GIVEN** a package that contains the verified prerequisites and Python packages
- **WHEN** the installer runs on a server without internet
- **THEN** the files are verified, copied into the server's cache and used

#### Scenario: Package with a wrong file
- **GIVEN** a package whose copy of WinSW does not match the manifest
- **WHEN** the installer runs
- **THEN** that copy is not used or cached, and the installer downloads WinSW instead, or in offline mode reports it as missing

### Requirement: The deploy tool brings the prerequisites from the PC
When asked to, the deploy tool SHALL download the prerequisites and the locked Python packages for
the server on the PC, verify them, keep them in the project's cache folder, and put in the package
those the server's cache does not already hold. Files already in the PC's cache and still matching
SHALL NOT be downloaded again.

#### Scenario: Preparing a package for a server without internet
- **GIVEN** the project's cache is empty
- **WHEN** the operator chooses to include the prerequisites
- **THEN** the PC downloads and verifies them, and the package contains every prerequisite and every locked Python package for the server

#### Scenario: Cache on the PC already filled
- **GIVEN** the project's cache already holds every verified file
- **WHEN** the deploy tool prepares the package again
- **THEN** nothing is downloaded

#### Scenario: Server already has part of them
- **GIVEN** the server's cache already holds verified copies of Python and DirectX
- **WHEN** the deploy tool prepares the package for that server
- **THEN** the package carries every other prerequisite but not those two

#### Scenario: Download fails on the PC
- **GIVEN** a prerequisite cannot be downloaded on the PC
- **WHEN** the deploy tool prepares the package
- **THEN** it says which file failed and does not send a package that claims to be complete

### Requirement: No third-party binaries in the repository
The repository SHALL NOT contain third-party executables, libraries, installers or packages. They
SHALL only be obtained from their official sources at install time.

#### Scenario: Repository contents
- **WHEN** the test suite lists the files tracked in the repository
- **THEN** none of them is an executable, a DLL, an installer, a wheel or a Python distribution archive
