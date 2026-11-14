"""Optional live observation output must not invalidate a valid question plan."""
import json

import dspy
import json_repair


class PlannerJSONAdapter(dspy.JSONAdapter):
    def parse(self, signature, completion):
        if "evidence_observations" in signature.output_fields:
            fields = json_repair.loads(completion)
            if isinstance(fields, dict) and "evidence_observations" not in fields:
                fields["evidence_observations"] = None
                completion = json.dumps(fields, ensure_ascii=False)
        return super().parse(signature, completion)
