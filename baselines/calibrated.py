"""Validation-only selective threshold; no held-out test labels used."""
from baselines.neural import NeuralBaseline
from ccn.types import PredictionStatus as S

class CalibratedNeural(NeuralBaseline):
    def calibrate(self,examples,target_accuracy=.99):
        if not 0<target_accuracy<=1: raise ValueError("Invalid target")
        self.confidence_threshold=0.
        rows=[]
        for a,b,c in examples:
            p=self.predict_pair(a,b)
            if p.status==S.ANSWER: rows.append((p.confidence,p.predicate==c))
        best=None
        for threshold in sorted({x[0] for x in rows}):
            accepted=[ok for confidence,ok in rows if confidence>=threshold]
            if sum(accepted)/len(accepted)>=target_accuracy:
                best=threshold
                break
        # Above one means abstain on every prediction.
        self.confidence_threshold=best if best is not None else float("inf")
        return self.confidence_threshold
