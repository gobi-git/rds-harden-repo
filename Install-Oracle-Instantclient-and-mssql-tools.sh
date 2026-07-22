#!/bin/bash
# Stage 1: Create /opt/oracle/instantclient directory if it doesn't exist
if [ ! -d "/opt/oracle/instantclient" ]; then
  mkdir -p /opt/oracle/instantclient
  echo "Created /opt/oracle/instantclient directory"
else
  echo "/opt/oracle/instantclient directory already exists"
fi

# Check if Oracle Instant Client is installed in /opt/oracle/instantclient_23_8
if [ -d "/opt/oracle/instantclient_23_8" ]; then
  echo "Oracle Instant Client is already installed in /opt/oracle/instantclient_23_8"
  lib_dir="/opt/oracle/instantclient_23_8"
else
  # Download instantclient if it doesn't exist
  if curl -o instantclient-basic-linux.x64-23.8.0.25.04.zip https://download.oracle.com/otn_software/linux/instantclient/2380000/instantclient-basic-linux.x64-23.8.0.25.04.zip; then
    # Unzip instantclient to /opt/oracle directory
	apt install unzip -y
    if unzip -o instantclient-basic-linux.x64-23.8.0.25.04.zip -d /opt/oracle; then
      lib_dir="/opt/oracle/instantclient_23_8"
    else
      echo "Failed to unzip instantclient"
      exit 1
    fi
  else
    echo "Failed to download instantclient"
    exit 1
  fi
fi

# Check if oracle-instantclient.conf already exists
if grep -q "$lib_dir" /etc/ld.so.conf.d/oracle-instantclient.conf &> /dev/null; then
  echo "/etc/ld.so.conf.d/oracle-instantclient.conf already configured"
else
  # Check if /etc/ld.so.conf.d/oracle-instantclient.conf exists before writing
  if [ ! -f /etc/ld.so.conf.d/oracle-instantclient.conf ]; then
    touch /etc/ld.so.conf.d/oracle-instantclient.conf
  fi
  # Write $lib_dir to the file
  echo "$lib_dir" | tee /etc/ld.so.conf.d/oracle-instantclient.conf > /dev/null
  ldconfig
  echo "/etc/ld.so.conf.d/oracle-instantclient.conf configured"
fi

# Check if ORACLE_HOME is already set
if [ -n "$ORACLE_HOME" ] && [ "$ORACLE_HOME" == "$lib_dir" ]; then
  echo "ORACLE_HOME is already set to $ORACLE_HOME"
else
  # Set ORACLE_HOME
  export ORACLE_HOME="$lib_dir"
  echo "ORACLE_HOME set to $ORACLE_HOME"
fi

# Check if LD_LIBRARY_PATH is already set
if grep -q "export LD_LIBRARY_PATH=$lib_dir" ~/.bashrc; then
  echo "LD_LIBRARY_PATH is already set in ~/.bashrc"
else
  # Add LD_LIBRARY_PATH to ~/.bashrc
  echo "export LD_LIBRARY_PATH=$lib_dir:\$LD_LIBRARY_PATH" >> ~/.bashrc
  export LD_LIBRARY_PATH=$lib_dir:$LD_LIBRARY_PATH
  echo "LD_LIBRARY_PATH set to $LD_LIBRARY_PATH"
fi

echo "Oracle Instantclient is set and configured"

#-----------------------
# Install MS-SQL tools
#-----------------------
#!/bin/bash
set +euo pipefail

# === Variables ===
WORKDIR="$(pwd)/microsoft-gpgkey"
KEY_URL="https://packages.microsoft.com/keys/microsoft.asc"
KEY_FILE="$WORKDIR/microsoft.asc"
KEYRING="/usr/share/keyrings/microsoft.gpg"
REPO_FILE="/etc/apt/sources.list.d/microsoft-prod.list"
REPO_LINE="deb [arch=amd64 signed-by=$KEYRING] https://packages.microsoft.com/debian/12/prod bookworm main"
#rm /etc/apt/sources.list.d/microsoft-prod.list
apt update -y

echo "=== Microsoft SQL Tools Installer for Debian 12 ==="

# Check if sqlcmd already exists
if command -v /opt/mssql-tools/bin/sqlcmd >/dev/null 2>&1; then
    echo "SQLCMD is already installed at: $(command -v sqlcmd)"
    sqlcmd -?
    echo "Skipping installation — SQLCMD is Installed."
    exit 0
fi

echo "Updating repositories and installing prerequisites..."
apt-get update -y
apt-get install -y curl apt-utils apt-transport-https ca-certificates gnupg

# Create temp folder
if [ ! -d "$WORKDIR" ]; then
    echo "Creating working directory at $WORKDIR..."
    mkdir -p "$WORKDIR"
fi

# Download GPG key
echo "Downloading Microsoft GPG key..."
curl -fsSL "$KEY_URL" | gpg --dearmor |  tee "$KEYRING" > /dev/null
chmod 0644 "$KEYRING"

# Add Microsoft repository (if not already added)
if [ ! -f "$REPO_FILE" ] || ! grep -qF "$REPO_LINE" "$REPO_FILE"; then
    echo "Adding Microsoft SQL repository..."
    echo "$REPO_LINE" | tee "$REPO_FILE" > /dev/null
else
    echo "Microsoft SQL repository already exists."
fi

# Update APT package list
echo "Updating package lists..."
apt-get update -y

# Install SQL tools
echo "Installing Microsoft SQL Tools..."
ACCEPT_EULA=Y apt-get install -y mssql-tools unixodbc-dev


# Reload PATH for current session
echo 'export PATH="$PATH:/opt/mssql-tools/bin"' >> ~/.bashrc
. ~/.bashrc
echo $PATH

# Verify installation with full path
echo "Verifying installation..."
if [ -x "/opt/mssql-tools/bin/sqlcmd" ]; then
    echo "SQLCMD binary found at: /opt/mssql-tools/bin/sqlcmd"
    /opt/mssql-tools/bin/sqlcmd -?
    echo "SQLCMD successfully installed."
else
    echo "SQLCMD installation failed - binary not found at expected location."
    exit 1
fi

# Cleanup
echo "Cleaning up temporary files..."
rm -rf "$WORKDIR"
echo "Cleanup complete."
echo "Microsoft SQL Tools Installation completed"

