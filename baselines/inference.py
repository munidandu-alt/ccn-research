from collections import defaultdict
from ccn.types import Prediction, PredictionStatus as S

def infer(query,predict_pair,operation_budget=4096,max_depth=8):
    if operation_budget < 0 or max_depth < 1:
        raise ValueError("Invalid limits")
    adjacency = defaultdict(list)
    for i,r in enumerate(query.premises):
        adjacency[r.subject].append((i,r))
    operations = 0
    stack = [(query.subject,frozenset({query.subject}),())]
    paths = []
    truncated = False
    while stack:
        node,seen,path = stack.pop()
        if node == query.object and path:
            paths.append(path)
            continue
        if len(path) >= max_depth:
            for _,r in adjacency[node]:
                if operations >= operation_budget:
                    return Prediction(None,0.,S.BUDGET_EXHAUSTED,operations)
                operations += 1
                if r.object not in seen:
                    truncated = True
            continue
        for i,r in adjacency[node]:
            if operations >= operation_budget:
                return Prediction(None,0.,S.BUDGET_EXHAUSTED,operations)
            operations += 1
            if r.object not in seen:
                stack.append((r.object,seen|{r.object},path+(i,)))
    if truncated:
        return Prediction(None,0.,S.BUDGET_EXHAUSTED,operations)
    answers = {}
    unknown = ambiguous = False
    for path in paths:
        predicate = query.premises[path[0]].predicate
        confidence = 1.
        for i in path[1:]:
            if operations >= operation_budget:
                return Prediction(None,0.,S.BUDGET_EXHAUSTED,operations)
            operations += 1
            result = predict_pair(predicate,query.premises[i].predicate)
            if result.status == S.BUDGET_EXHAUSTED:
                return Prediction(None,0.,S.BUDGET_EXHAUSTED,operations)
            if result.status == S.INCONSISTENT:
                return Prediction(None,0.,S.INCONSISTENT,operations)
            if result.status == S.AMBIGUOUS:
                ambiguous = True
                break
            if result.status != S.ANSWER:
                unknown = True
                break
            if result.predicate is None:
                raise RuntimeError("ANSWER without predicate")
            predicate = result.predicate
            confidence = min(confidence,result.confidence)
        else:
            if predicate not in answers or confidence > answers[predicate][0]:
                answers[predicate] = (confidence,path)
    if ambiguous or len(answers)>1:
        return Prediction(None,0.,S.AMBIGUOUS,operations)
    if unknown or not answers:
        return Prediction(None,0.,S.UNKNOWN,operations)
    predicate,(confidence,proof) = next(iter(answers.items()))
    return Prediction(predicate,confidence,S.ANSWER,operations,proof=proof)
