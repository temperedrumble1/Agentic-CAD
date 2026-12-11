"""Recovery helpers."""
import time

class CircuitBreaker:
    def __init__(self, fail_max=3, reset_sec=30):
        self.fail_max=fail_max; self.reset_sec=reset_sec
        self.fail=0; self.open_until=0
    def allow(self):
        if time.time()<self.open_until: return False
        if self.fail>=self.fail_max: self.fail=0
        return True
    def success(self): self.fail=0; self.open_until=0
    def failure(self):
        self.fail+=1
        if self.fail>=self.fail_max: self.open_until=time.time()+self.reset_sec
    def state(self): return {"fail":self.fail,"open_until":self.open_until,"open":time.time()<self.open_until}
