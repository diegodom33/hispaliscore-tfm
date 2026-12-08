from database import get_connection

connection = get_connection()
print("Conexión OK")

cursor = connection.cursor()
cursor.execute("SELECT USER, SYSDATE FROM dual")
print(cursor.fetchone())

connection.close()