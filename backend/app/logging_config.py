import json
import logging
from datetime import datetime,timezone

class JsonFormatter(logging.Formatter):
    def format(self, record):
        result={"time":datetime.now(timezone.utc).isoformat(),"level":record.levelname,
                "event":record.getMessage(),"logger":record.name}
        for key in ("item_id","chunk_count","error","provider_status","operation","request_id","method","path","status","duration_ms"):
            if hasattr(record,key): result[key]=getattr(record,key)
        if record.exc_info: result["exception"]=self.formatException(record.exc_info)
        return json.dumps(result)

def setup_logging():
    logger=logging.getLogger("app")
    handler=logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logger.handlers=[handler]
    logger.propagate=False
    logger.setLevel(logging.INFO)
    # Avoid provider request URLs and verbose network logs.
    logging.getLogger("httpx").setLevel(logging.WARNING)
