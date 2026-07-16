import sqlite3

# Connect to the database
conn = sqlite3.connect('instance/study_assistant.db')
conn.row_factory = sqlite3.Row  # This allows column access by name
cursor = conn.cursor()

# Read all users
cursor.execute("SELECT * FROM user")
users = cursor.fetchall()
print("=== USERS ===")
for user in users:
    print(f"ID: {user['id']}, Username: {user['username']}, Email: {user['email']}")

# Read chat history for a specific user (e.g., user_id = 1)
user_id = 1
cursor.execute("""
    SELECT timestamp, type, content, question, answer 
    FROM chat_history 
    WHERE user_id = ? 
    ORDER BY timestamp DESC
""", (user_id,))
history = cursor.fetchall()
print(f"\n=== CHAT HISTORY for user {user_id} ===")
for row in history:
    print(f"{row['timestamp']} | {row['type']} | {row['content'] or row['question']}")

conn.close()