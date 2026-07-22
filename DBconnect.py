import boto3
import sys
import os
import re
import json
import string
import random
import secrets
import pymssql
import time
import mysql.connector
import pymysql
import oracledb
import psycopg2 
import subprocess
import logging
from psycopg2 import sql
from datetime import datetime
from botocore.exceptions import ClientError

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

oracledb.init_oracle_client(lib_dir="/opt/oracle/instantclient_23_8")
print(oracledb.clientversion())

#Initiate RDS Client
rds_client = boto3.client('rds', region_name=os.getenv('RegionName'))
def update_options_group(oglist):
    existing_options = {}
    for og in oglist:
        response = rds_client.describe_option_groups(OptionGroupName=og)
        for option in response['OptionGroupsList'][0]['Options'][0]['OptionSettings']:
            if og in existing_options:
                existing_options[og][option['Name']]=option["Value"] if 'Value' in option else ''
                #existing_options[og].append({'Name': option["Name"],'Value':option['Value'] if 'Value' in option else ''}) 
            else:
                existing_options[og] = {option["Name"]:option['Value'] if 'Value' in option else ''}
                #existing_options[option['Name']]=option['Value'] if 'Value' in option else ''
      
    #print(existing_options)
    if os.environ.get('EngineType','Mariadb') in jsondata:
        for key,value in jsondata[os.environ.get('EngineType','Mariadb')].items():
            if key != "optionname":
                for optionlist in value['options']:
                    missingogdata ={}
                    if key in existing_options and optionlist["name"] in existing_options[key]:
                        #print(f"Checking for - {optionlist['name']}")
                        #print(f"Finding {optionlist['value']}")
                        missingogdata = set(sorted(optionlist['value']))-(set((existing_options[key][optionlist["name"]]).split(",")))

                        #print(missingogdata)
                        if missingogdata:
                            print(f"Existing Optiongroup Values are: {existing_options[key][optionlist['name']]}")
                            print(f"Updating Optiongroup Values to: {optionlist['name']} ={missingogdata}")
                            response = rds_client.modify_option_group(
                                OptionGroupName = key,
                                OptionsToInclude = [
                                    {
                                        'OptionName': jsondata[os.environ.get('EngineType','Mariadb')][key]['optionname'],
                                        'OptionSettings': [
                                            {
                                                'Name': optionlist["name"],
                                                'Value': f"{existing_options[key][optionlist['name']]},{','.join(missingogdata)}",
                                            },
                                        ]
                                    },
                                ],
                                ApplyImmediately = False
                            )
                        else:
                            print(f"Optiongroup - {optionlist['name']} is already having Option Setting{optionlist['value']}, Skipping update..")
                            print(f"Existing Optiongroup values are: {existing_options[key][optionlist['name']]},{','.join(missingogdata)}")
                            
def modify_parameters(group_name, parameters, DBEngine):
    """Modify RDS parameters based on parameter group, data type and DBEngine"""
    try:
        paginator = rds_client.get_paginator('describe_db_parameters')
        existing_params = {}
        
        # Get existing parameters
        for response in paginator.paginate(DBParameterGroupName=group_name):
            for param in response['Parameters']:
                existing_params[param['ParameterName']] = {
                    'value': param.get('ParameterValue', ''),
                    'datatype': param.get('DataType', '')
                }
        
        params_to_update = []
        
        for param in parameters:
            param_name = param['name']
            param_value = param['value']
            param_datatype = param.get('datatype', '').lower()
            
            if param_name in existing_params:
                # Handle boolean parameters
                if param_datatype == 'boolean':
                    current_value = str(existing_params[param_name]['value']).lower()
                    new_value = str(param_value).lower()
                    
                    if current_value != new_value:
                        params_to_update.append({
                            'ParameterName': param_name,
                            'ParameterValue': new_value,
                            'ApplyMethod': param['apply_method']
                        })
                        print(f"The parameter '{param_name}' is updating value '{current_value}' to '{new_value}'")
                else:
                    # Handle non-boolean parameters
                    existing_value_set = set(existing_params[param_name]['value'].split(',')) if existing_params[param_name]['value'] else set()
                    new_value_set = set(param_value.split(','))
                    missing_data = new_value_set - existing_value_set
                    
                    if param_name =='log_statement' and DBEngine in ["Postgresql", "Aurorapostgresql"]:                        
                            if param_name in existing_params:
                                params_to_update.append({
                                    'ParameterName': param_name,
                                    'ParameterValue': 'none',
                                    'ApplyMethod': param['apply_method']
                                })
                                print(f"Updating log_statement to 'none' in {group_name}")
                    elif missing_data:
                        new_parameter_value = f"{existing_params[param_name]['value']},{','.join(missing_data)}" if existing_params[param_name]['value'] else ','.join(missing_data)
                        params_to_update.append({
                            'ParameterName': param_name,
                            'ParameterValue': new_parameter_value,
                            'ApplyMethod': param['apply_method']
                        })
                        print(f"Updating parameter '{param_name}' to '{new_parameter_value}'")
                    
            else:
                # Add new parameter
                params_to_update.append({
                    'ParameterName': param_name,
                    'ParameterValue': param_value,
                    'ApplyMethod': param['apply_method']
                })
                print(f"Adding new parameter '{param_name}' with value '{param_value}'")
        
        # Update parameters if needed
        if params_to_update:
            response = rds_client.modify_db_parameter_group(
                DBParameterGroupName=group_name,
                Parameters=params_to_update
            )
            if response['ResponseMetadata']['HTTPStatusCode'] == 200:
                print(f" Successfully updated parameters for {group_name}")
            else:
                print(f" Failed to update parameters for {group_name}")
        else:
            print(f" No parameters to update for {group_name}")
            
    except Exception as e:
        print(f" Error: {str(e)}")
        
def get_secret_value(secret_arn):
    # Initialize AWS Secrets Manager client
    secrets_manager = boto3.client('secretsmanager', region_name=os.getenv('RegionName'))
    secret_name = secrets_manager.get_secret_value(SecretId=secret_arn)
    secret_dict = json.loads(secret_name['SecretString'])
    db_username = secret_dict['username']
    db_password = secret_dict['password']
    #print(db_password)
    return db_username, db_password
  
def strToList(*, inputList, sep=None):
        sep = ',' if not sep else sep
        return [item.strip() for item in inputList.split(sep)]

def execute_sqlqueries(conn, sql_script):
    cur = conn.cursor()
    raw_queries = strToList(inputList=sql_script, sep=";")
    try:
        for query in raw_queries:
            if query:
                print(query)
                query = query.strip()
                try:
                    cur.execute(query)
                    result = cur.fetchall()
                    for row in result:
                        print(row)
                    conn.commit()
                    print ('Query executed sucess')
                except Exception as fetch_error:
                    print('Query executed successfully but no results to fetch')
    except Exception as error:
        print(f"Error executing query: {error}")
        conn.rollback() #Rollback on error
    finally:
        cur.close()
    print('All queries executed successfully')
  
#Function for Oracle database 
def execute_oracle_script(conn, lines):
    cur = conn.cursor()
    
    # Function to remove unwanted lines
    def should_exclude_line(line):
        return (line.startswith("--") or 
                line.startswith("------") or
                line.lower().startswith("spool") or
                line.startswith("/*--") or
                line.startswith("--*/"))

    # Pass to clean the lines, omitting unwanted lines
    cleaned_lines = []
    for line in lines.splitlines():
        line = line.strip()
        if not should_exclude_line(line):
            cleaned_lines.append(line)
    
    # Remove Multi-line comments
    in_multiline_comment = False
    result_lines = []
    for line in cleaned_lines:
        # Check for multi-line comment start
        if '/*' in line and not line.startswith("/*--"):
            in_multiline_comment = True
        
        # If we are inside a multi-line comment, skip the line
        if in_multiline_comment:
            # Check for multi-line comment end
            if '*/' in line and not line.startswith("--*/"):
                in_multiline_comment = False
            continue  # Skip this line
        
        result_lines.append(line)
# (?:;|GO) Matches either ; or GO, re.IGNORECASE to match all cases, (?=\s*$) delimiter followed by whitespaces
    result = [re.split(r'(?:;|GO)(?=\s*$)', line, flags=re.IGNORECASE) for line in result_lines] 
    raw_queries = [item for sublist in result for item in sublist]
    
    for query in raw_queries:
        query = query.strip()  # Remove leading/trailing whitespace
        if query:
            if query.startswith("begin"):
                query=query+';'
            print(query)
            try:
                cur.execute(query)
                conn.commit()
                print('Query executed successfully')
            except Exception as error:
                print(f"Error executing query: {error}")
                conn.rollback()  # Rollback on error
    
    cur.close()  # Close the cursor
    print('All queries executed successfully')

#Function for MSSQL database 
def execute_sql_file_sqlcmd(endpoint, DB_Name, username, password, file_path):
    try:
        # Ensure the file path
        file_path = os.path.abspath(file_path)
        logger.info(f"Resolved absolute file path:  {file_path}")
        if not os.path.exists(file_path):
            logger.error(f"File {file_path} not found (after resolving absolute path)")
            return
        escaped_path = file_path.replace(' ', '\\ ')
        command = [
            'sqlcmd',
            '-S', endpoint,
            '-d', 'master',
            '-U', username,
            '-P', password,
            '-i', escaped_path
        ]           
        result = subprocess.run(command, capture_output=True, text=True)
        print(f"stdout: {result.stdout}")
        print(f"stdout: {result.stderr}")
        
        if result.returncode == 0:
            logger.info(f"MSSQL file {file_path} executed successfully")
        else:
            logger.error(f"Error executing SQL file {file_path}: {result.stderr}")
    except Exception as e:
        logger.error(f"Error executing {file_path}: {e}")

def oracle():
    try:
        cx_Oracle.init_oracle_client()
    except Exception as err:
        print("Error connecting: cx_Oracle.init_oracle_client()")
        print(err)
        sys.exit(1)
    
def fetch_db_endpoint(dbname):
    response_DBName=""
    response_secret=""
    awsmanaged=False
    optiongroupslist=[]
    response = rds_client.describe_db_instances(
        DBInstanceIdentifier=dbname)['DBInstances'][0]
    #print (response)
    response_endpoint=response['Endpoint']['Address']
    response_port = response['Endpoint']['Port']
    if os.getenv('DBEnginetype') == 'Mariadb':
      response_optiongroupmemberships = response['OptionGroupMemberships']
      for optiongroup in response_optiongroupmemberships:
        optiongroupslist.append(optiongroup['OptionGroupName'])
    try:
        if 'DBName' in response:
            response_DBName = response['DBName']
        if 'DBClusterIdentifier' in response:
            response_DBClusterIdentifier = response['DBClusterIdentifier']
            #test_response = rds_client.describe_db_clusters(DBClusterIdentifier=response_DBClusterIdentifier)
            #print("test_response", test_response)
            response_secret = rds_client.describe_db_clusters(DBClusterIdentifier=response_DBClusterIdentifier)['DBClusters'][0]['MasterUserSecret']['SecretArn']
        else:
            response_secret=response['MasterUserSecret']['SecretArn']
    except Exception as e:
      print("Error occured in DB_fetch_endpoint", e)
    return response_endpoint, response_port, response_DBName, response_secret, optiongroupslist
    
dbNameList = strToList(inputList=os.environ.get('DBIdentifier'))
#print (os.getenv('Port'))
file_paths={"Postgres":os.path.join(os.environ.get("WORKSPACE"), 'aws-rds/PostDBScripts/Postgresql/postgres_query.sql'),
"Mariadb":os.path.join(os.environ.get("WORKSPACE"), 'aws-rds/PostDBScripts/MariaDB/mariadb_query.sql'),
"Oracledb":[os.path.join(os.environ.get("WORKSPACE"), 'aws-rds/PostDBScripts/Oracle/a_hardening.sql'),
os.path.join(os.environ.get("WORKSPACE"), 'aws-rds/PostDBScripts/Oracle/b_audit19c.sql')],
"Auroramysql":os.path.join(os.environ.get("WORKSPACE"), 'aws-rds/PostDBScripts/Auroramysql/auroramysql_query.sql'),
"Aurorapostgres":os.path.join(os.environ.get("WORKSPACE"), 'aws-rds/PostDBScripts/Aurorapostgresql/aurorapostgres_query.sql'),
"MSSQL":[
os.path.join(os.environ.get("WORKSPACE"), 'aws-rds/PostDBScripts/MSSQL/1_100-PostProvisioningScripts.sql'),
os.path.join(os.environ.get("WORKSPACE"), 'aws-rds/PostDBScripts/MSSQL/2_600-Function-CreateHallengrenDatabaseSelect.sql'),
os.path.join(os.environ.get("WORKSPACE"), 'aws-rds/PostDBScripts/MSSQL/3_700-Procedure-CreateHallengrenCommandExecute.sql'),
os.path.join(os.environ.get("WORKSPACE"), 'aws-rds/PostDBScripts/MSSQL/4_700-Procedure-CreateHallengrenDatabaseIntegrityCheck.sql'),
os.path.join(os.environ.get("WORKSPACE"), 'aws-rds/PostDBScripts/MSSQL/5_700-Procedure-CreateHallengrenIndexOptimize.sql'),
os.path.join(os.environ.get("WORKSPACE"), 'aws-rds/PostDBScripts/MSSQL/6_800-Agent-CreateHallengrenMaintenanceJobs_AWS.sql')],
"MySQL":os.path.join(os.environ.get("WORKSPACE"), 'aws-rds/PostDBScripts/MySQL/MySQL_query.sql')
}

# Get the parameter environment variable
env_param_group_name = os.getenv('DBParameterGroupName')

# Load the configuration from the JSON file
with open(f"{os.path.join(os.environ.get('WORKSPACE'), 'aws-rds/PostDBScripts/rds-parameters.json')}") as config_file:
    config_data = json.load(config_file)
    
# Iterate over each parameter group and modify parameters
for group in config_data['parameter_groups']:
    if group['DBEngine']==os.getenv('DBEnginetype'):
        group_name = group['group_name'].replace('${DBParameterGroupName}', env_param_group_name)
        parameters = group['parameters']
        modify_parameters(group_name, parameters, group['DBEngine'])

# Load the options_configuration from the JSON file
with open(f"{os.path.join(os.environ.get('WORKSPACE'), 'aws-rds/PostDBScripts/rds-options-group.json')}") as config_file:
    jsondata = config_file.read()
    jsondata = jsondata.replace('${DBOptionGroupName}', os.environ.get('DBOptionGroupName',''))
    jsondata = json.loads(jsondata)

def create_secret_dbops(db_engine, db_name, host, region_name, database_arn):
    dbops = ''
    password = ''
    new_password = ''.join([secrets.choice(string.digits) for _ in range(2)] +
    [secrets.choice(string.ascii_letters + string.digits + '#$_') for _ in range(14)])
    
    # Secret name format
    secret_name = f"rds-dbops-{db_engine}-{db_name}"
    current_datetime = datetime.now()
    formatted_datetime = current_datetime.strftime("%Y-%m-%d %H:%M:%S")
    
    # Create the secret
    secrets_manager = boto3.client('secretsmanager', region_name=os.getenv('RegionName'))
    secret_value = {
        'username': "dbops",
        'password': new_password,
        'host': host,
        'engine': db_engine,
        'dbname': db_name,
		'created': formatted_datetime
    }

    secret_metadata = {
        'name': secret_name,
        'description': f"Credentials for {db_engine} database {db_name}",
        'database_arn': database_arn  # Adding database ARN to secret metadata
    }
    
    tags = [
        {'Key': 'database-arn', 'Value': database_arn},
        {'Key': 'dbtype', 'Value': 'existing-db'}  # Adding additional tag for dbtype
    ]

    try:
        response = secrets_manager.create_secret(
            Name=secret_name,
            Description=f"Credentials for {db_engine} database {db_name}",
            SecretString=json.dumps(secret_value),
            Tags=tags
        )
        secret_arn = response['ARN']
        print(f"dbops Secret created successfully: The ARN is {secret_arn}")
        # Associate the database with the secret
        secrets_manager.tag_resource(
            SecretId=secret_arn,
            Tags=[{'Key': 'database-arn', 'Value': database_arn}]
        )
        
    except Exception as e:
        print(f"Error in create_secret_dbops: {str(e)}")
        raise
    return new_password

def update_dbopspassword_Postgresql(endpoint, port, DB_Name, username, password, new_password):
  try:
      conn = psycopg2.connect(host = endpoint, database = DB_Name , port = port, user = username, password = password)
      cur = conn.cursor()
      cur.execute(f"ALTER ROLE {username} WITH PASSWORD '{new_password}';")
      conn.commit()
      print(f"PostgreSQL: dbops password updated successfully.")
  except Exception as e:
      print(f"PostgreSQL: Error updating password: {e}")
  finally:
      cur.close()
      conn.close()

def update_dbopspassword_Mariadb(endpoint, port, DB_Name, username, password, new_password):
    try:
        conn = mysql.connector.connect(host = endpoint, database = DB_Name, port = port, user = username, password = password)
        cur = conn.cursor()
        cur.execute(f"ALTER USER 'dbops'@'%' IDENTIFIED BY '{new_password}';")
        conn.commit()
        print(f"MariaDB: dbops password updated successfully.")
    except Exception as e:
        print(f"MariaDB: Error updating password: {e}")
    finally:
        cur.close()
        conn.close()

def update_dbopspassword_Aurorapostgresql(endpoint, port, DB_Name, username, password, new_password):
    try:
        conn = psycopg2.connect(host = endpoint, user = username, port = port, password = password, database = DB_Name)
        cur = conn.cursor()
        cur.execute(f"ALTER USER {username} WITH PASSWORD '{new_password}';")
        conn.commit()
        print(f"Aurora PostgreSQL: dbops password updated successfully.")
    except Exception as e:
        print(f"Aurora PostgreSQL: Error updating password: {e}")
    finally:
        cur.close()
        conn.close()

def update_dbopspassword_Auroramysql(endpoint, port, DB_Name, username, password, new_password):
    try:
        conn = pymysql.connect(host = endpoint, user = username, port = port, password = password, db = DB_Name)
        cur = conn.cursor()
        cur.execute(f"ALTER USER '{username}'@'%' IDENTIFIED BY '{new_password}';")
        conn.commit()
        print(f"Aurora MySQL: dbops password updated successfully.")
    except Exception as e:
        print(f"Aurora MySQL: Error updating password: {e}")
    finally:
        cur.close()
        conn.close()
        
def update_dbopspassword_Oracle(endpoint, port, DB_Name, username, password, new_password, dsn):
    try:
        dsn = (f'{endpoint}:{port}/{DB_Name}')
        conn = oracledb.connect(user = username, password = password, dsn = dsn)
        cursor = conn.cursor()
        sql_statement = f'''ALTER USER dbops IDENTIFIED BY "{new_password}"'''
        cursor.execute(sql_statement)
        print(f"Oracle: DBOPS password updated successfully.")
    except Exception as e:
        print(f"Oracle: Error updating password: {e}")
    finally:
        cursor.close()
        conn.close()

def update_dbopspassword_MySQL(endpoint, port, DB_Name, username, password, new_password):
    try:
        conn = pymysql.connect(host = endpoint, user = username, port = port, password = password, database = DB_Name)
        cur = conn.cursor()
        cur.execute(f"ALTER USER 'dbops'@'%' IDENTIFIED BY '{new_password}';")
        conn.commit()
        print(f"MySQL: dbops password updated successfully.")
    except Exception as e:
        print(f"MySQL: Error updating password: {e}")
    finally:
        cur.close()
        conn.close()       
      
def update_dbopspassword_MSSQL(username, password, new_password):
    try:
        conn = pymssql.connect(host = endpoint, user = username, port = port, password = password, database = 'master')
        cursor = conn.cursor()
        cursor.execute(f"ALTER LOGIN {username} WITH PASSWORD='{new_password}';")
        conn.commit()
        print(f"MSSQL: dbops password updated successfully.")
    except Exception as e:
        print(f"MSSQL: Error updating password: {e}")
    finally:
        cursor.close()
        conn.close()      
        
def main():
    file_path=""
    funcall = "update_dbopspassword_"
    for dbName in dbNameList:
        try:
            print("Main function")
            database_arn = f"arn:aws:rds:{os.getenv('RegionName')}:{os.getenv('AccountNo')}:db:{dbName}" #Construct database ARN
            endpoint, port, DB_Name, secret_arn, optiongrouplist = fetch_db_endpoint(dbName)
            
            if optiongrouplist: # If optiongrouplist has value then proceed to next step
                update_options_group(optiongrouplist)
            username, password = get_secret_value(secret_arn)
            print('Executing Post DB Script for', os.getenv('DBEnginetype'))
            lines = []
            conn = None
            cur = None
            
            workspace_path = os.environ.get("WORKSPACE")
            print(f"Workspace path:", {workspace_path})
            
            if os.getenv('DBEnginetype')=='Postgresql':
                file_path=file_paths['Postgres']
                if not DB_Name:
                    DB_Name='postgres'
                conn = psycopg2.connect(host = endpoint, database = DB_Name , port = port, user = username, password = password)
            elif os.getenv('DBEnginetype')=='Mariadb':
                file_path=file_paths['Mariadb']
                conn = mysql.connector.connect(host = endpoint, database = DB_Name, port = port, user = username, password = password)
            elif os.getenv('DBEnginetype')=='Oracle':
                dsn = (f'{endpoint}:{port}/{DB_Name}')
                conn = oracledb.connect(user = username, password = password, dsn = dsn)
                oracle_file_paths=file_paths['Oracledb']
                for file_path in oracle_file_paths:
                    if file_path.endswith('.sql'):
                            print(f"Executing: {file_path}")
                    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                        lines = f.read()
                        print (f"Running query on database - {dbName}")
                    execute_oracle_script(conn, lines)
                    print (f'Connected to {dbName} Database and executed the PostDBscript successfully')
            elif os.getenv('DBEnginetype')=='Auroramysql':
                file_path=file_paths['Auroramysql']
                conn = pymysql.connect(host = endpoint, user = username, port = port, password = password, database = DB_Name)
            elif os.getenv('DBEnginetype')=='Aurorapostgresql':
                file_path=file_paths['Aurorapostgres']
                conn = psycopg2.connect(host = endpoint, user = username, port = port, password = password, database = DB_Name)
            elif os.getenv('DBEnginetype')=='MySQL':
                file_path=file_paths['MySQL']
                conn = pymysql.connect(host = endpoint, user = username, port = port, password = password, database = DB_Name)
            elif os.getenv('DBEnginetype')=='MSSQL':
                conn = pymssql.connect(host = endpoint, user = username, port = port, password = password, database = 'master')
                mssql_file_paths=file_paths['MSSQL']
                for file_path in mssql_file_paths:
                    if file_path.endswith('.sql'):
                            print(f"Executing: {file_path}")
                    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                        lines = f.read()
                        print (f"Running query on database - {dbName}")
                    execute_sql_file_sqlcmd(endpoint, DB_Name, username, password, file_path)
                conn.close()
            if os.getenv('DBEnginetype') == 'Oracle':
                print('Proceeding to update DBOPS password...')
                database_arn = database_arn
                new_password = create_secret_dbops(db_engine=os.getenv('DBEnginetype'), db_name=dbName, host=endpoint, region_name=os.getenv('RegionName'), database_arn=database_arn)
                dsn = (f'{endpoint}:{port}/{DB_Name}')
                update_dbopspassword_Oracle(endpoint, port, DB_Name, username, password, new_password, dsn)
            else:
                if os.getenv('DBEnginetype')!='MSSQL':
                    with open(file_path, 'r') as f:
                        sql_script = f.read()
                    print (f"Running query on database - {dbName}")
                    execute_sqlqueries(conn, sql_script)
                    print (f'Connected to {dbName} database and executed the PostDBscript successfully')
                    conn.close()
                print('Creating Secrets for DBOPS')
                dbops_password = create_secret_dbops(db_engine=os.getenv('DBEnginetype'), db_name=dbName, host=endpoint, region_name=os.getenv('RegionName'), database_arn=database_arn)
                time.sleep(5)
                funcall = funcall+os.getenv('DBEnginetype') # funcall used to trigger the 'update_dbopspassword_' function
                globals()[funcall](endpoint, port, DB_Name, username, password, dbops_password)
                
        except  Exception as ex:
            print ("Error:" + str(ex))

if __name__ == "__main__":
    main()
