"""QA / supervisor alerts. Pub/Sub when ALERT_TOPIC is set (Phase 4), otherwise in-memory only.
In-memory alerts are shown on the dashboard either way."""
import collections
import json
import logging
import time

from app import config

log = logging.getLogger("saathi.alerts")


class Alerts:
    def __init__(self):
        self.recent = collections.deque(maxlen=50)
        self.publisher = None
        if config.ALERT_TOPIC:
            from google.cloud import pubsub_v1
            self.publisher = pubsub_v1.PublisherClient()
            self.topic = self.publisher.topic_path(config.PROJECT, config.ALERT_TOPIC)
            log.info("Alerts: Pub/Sub %s", self.topic)

    def send(self, role: str, message: str, ref: str = ""):
        alert = {"t": time.time(), "role": role, "message": message, "ref": ref}
        self.recent.appendleft(alert)
        if self.publisher:
            try:
                self.publisher.publish(self.topic, json.dumps(alert).encode(), role=role)
            except Exception as e:
                log.warning("Pub/Sub publish failed: %s", e)
        log.info("ALERT to %s: %s %s", role, message, ref)
        return alert
