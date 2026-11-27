"""Chat inference is independent of HTTP lifetimes and workflow job duration."""

import os
import threading
from ai_neo.agent_chat import respond_to_agent
from ai_neo.agent_memory.chat_queue import chat_error
from ai_neo.resource_limits import ResourceLimitError


def chat_once(store, request=None):
    item = store.claim_chat()
    if item is None:
        return False
    try:
        respond_to_agent(store, item['user_id'], item['company_id'], item['agent_id'], item['question'],
                         item['request_id'], request=request, lease=item['lease'])
    except ResourceLimitError:
        pass  # Deferred without invoking the model; the next quota slot can handle it.
    except Exception as error:
        print(f"Chat {item['request_id']}: {chat_error(error)}", flush=True)
    return True


def start_chat_workers(store, stopping):
    parallel = max(1, min(4, int(os.environ.get('NEO_CHAT_CONCURRENCY', '1'))))

    def loop():
        while not stopping.is_set():
            try:
                if not chat_once(store):
                    stopping.wait(1)
            except Exception as error:
                print(f'Chat worker: {type(error).__name__}; thử lại sau 2 giây.', flush=True)
                stopping.wait(2)

    threads = [threading.Thread(target=loop, name=f'chat-worker-{n}', daemon=True) for n in range(parallel)]
    for thread in threads:
        thread.start()
    return threads
