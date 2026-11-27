import sqlite3

conn = sqlite3.connect('instance/database.db')
cursor = conn.cursor()
# Виконати скрипт (можна записати код вище у файл dump.sql)
with open('dump.sql', 'r', encoding='utf-8') as f:
    cursor.executescript(f.read())
conn.commit()
conn.close()
print("Тестові дані успішно додано!")