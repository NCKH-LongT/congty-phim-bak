"""Journal tables, triggers and factual history backfill."""




class MemorySchemaMixin:
    @staticmethod
    def init_memory(connection, add_column):
        add_column('agent_chats', 'actions_json', "TEXT NOT NULL DEFAULT '{}' ")
        connection.executescript('''
            CREATE TABLE IF NOT EXISTS agent_profiles (
                agent_id TEXT PRIMARY KEY REFERENCES agents(id) ON DELETE CASCADE,
                personality TEXT NOT NULL, interests TEXT NOT NULL, speaking_style TEXT NOT NULL,
                wish TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS agent_journal (
                id TEXT PRIMARY KEY, company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
                agent_id TEXT NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
                kind TEXT NOT NULL, detail TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            CREATE INDEX IF NOT EXISTS journal_agent_day ON agent_journal(agent_id,created_at DESC);
            CREATE TABLE IF NOT EXISTS agent_chat_requests (
                company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
                agent_id TEXT NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                request_id TEXT NOT NULL, question TEXT NOT NULL, status TEXT NOT NULL,
                lease TEXT NOT NULL, updated_at INTEGER NOT NULL, response_json TEXT NOT NULL DEFAULT '{}',
                PRIMARY KEY(company_id,agent_id,user_id,request_id));
            CREATE INDEX IF NOT EXISTS chat_request_pending ON agent_chat_requests(agent_id,status,updated_at);
            CREATE TABLE IF NOT EXISTS office_task_dependencies (
                task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
                predecessor_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
                PRIMARY KEY(task_id,predecessor_id), CHECK(task_id<>predecessor_id));
            CREATE TRIGGER IF NOT EXISTS journal_task_assigned AFTER INSERT ON tasks BEGIN
                INSERT OR IGNORE INTO agent_journal(id,company_id,agent_id,kind,detail,created_at)
                VALUES ('assigned:'||NEW.id,NEW.company_id,NEW.agent_id,'assigned',NEW.title,NEW.created_at);
            END;
            DROP TRIGGER IF EXISTS journal_task_decided;
            CREATE TRIGGER journal_task_decided AFTER UPDATE OF status ON tasks
            WHEN NEW.status<>OLD.status BEGIN
                INSERT INTO agent_journal(id,company_id,agent_id,kind,detail)
                VALUES (lower(hex(randomblob(16))),NEW.company_id,NEW.agent_id,
                        CASE NEW.status WHEN 'done' THEN 'approved' WHEN 'cancelled' THEN 'cancelled' ELSE 'rejected' END,NEW.title);
            END;
            CREATE TRIGGER IF NOT EXISTS journal_task_output AFTER UPDATE OF status ON task_outputs
            WHEN NEW.status<>OLD.status BEGIN
                INSERT INTO agent_journal(id,company_id,agent_id,kind,detail)
                SELECT lower(hex(randomblob(16))),company_id,agent_id,NEW.status,title FROM tasks WHERE id=NEW.task_id;
            END;
            CREATE TRIGGER IF NOT EXISTS journal_coin AFTER INSERT ON coin_ledger BEGIN
                INSERT OR IGNORE INTO agent_journal(id,company_id,agent_id,kind,detail,created_at)
                VALUES ('coin:'||NEW.id,NEW.company_id,NEW.agent_id,'finance',
                    NEW.note||' ('||NEW.amount||' xu; còn '||NEW.balance_after||' xu)',NEW.created_at);
            END;
            CREATE TRIGGER IF NOT EXISTS journal_chat AFTER INSERT ON agent_chats BEGIN
                INSERT OR IGNORE INTO agent_journal(id,company_id,agent_id,kind,detail,created_at)
                VALUES ('chat:'||NEW.id,NEW.company_id,NEW.agent_id,'chat',NEW.question,NEW.created_at);
            END;
            CREATE TRIGGER IF NOT EXISTS journal_workflow AFTER UPDATE OF status ON workflow_jobs
            WHEN NEW.status<>OLD.status AND NEW.agent_id IS NOT NULL BEGIN
                INSERT INTO agent_journal(id,company_id,agent_id,kind,detail)
                VALUES (lower(hex(randomblob(16))),NEW.company_id,NEW.agent_id,'workflow',NEW.title||': '||NEW.status);
            END;
            CREATE TRIGGER IF NOT EXISTS journal_dialogue AFTER INSERT ON office_dialogues
            WHEN NEW.speaker_kind='agent' BEGIN
                INSERT OR IGNORE INTO agent_journal(id,company_id,agent_id,kind,detail,created_at)
                VALUES ('dialogue:'||NEW.id,NEW.company_id,NEW.speaker_id,'conversation',
                    'Nói với '||NEW.target_name||': '||NEW.text,datetime(NEW.created_at,'unixepoch'));
            END;
        ''')
        add_column('agent_chat_requests', 'error_text', "TEXT NOT NULL DEFAULT ''")
        add_column('agent_chat_requests', 'queued_at', 'INTEGER NOT NULL DEFAULT 0')
        add_column('agent_chat_requests', 'next_at', 'INTEGER NOT NULL DEFAULT 0')
        connection.execute('CREATE INDEX IF NOT EXISTS chat_queue ON agent_chat_requests(status,updated_at,queued_at)')
        # Backfill only facts with their original timestamps; never invent an earlier day.
        connection.execute("""INSERT OR IGNORE INTO agent_journal SELECT 'assigned:'||id,company_id,
            agent_id,'assigned',title,created_at FROM tasks""")
        connection.execute("""INSERT OR IGNORE INTO agent_journal SELECT 'chat:'||id,company_id,
            agent_id,'chat',question,created_at FROM agent_chats""")
        connection.execute("""INSERT OR IGNORE INTO agent_journal SELECT 'coin:'||id,company_id,
            agent_id,'finance',note||' ('||amount||' xu; còn '||balance_after||' xu)',created_at FROM coin_ledger""")
