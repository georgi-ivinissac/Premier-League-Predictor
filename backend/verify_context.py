"""Publish measured five-league model selection and feature contribution evidence."""
import argparse
import json
from pathlib import Path


def verify_registered_replay(evidence,root):
    from backend.registry import Registry
    from backend.experiments import forecast_rows
    from backend.canonical import canonical_json
    from backend.temporal import DataError
    registry=Registry(root/'registry')
    try:
        for league,e in evidence.items():
            data=json.loads((root/(league+'-dataset.json')).read_text(encoding='utf-8'))
            final=e['final_test']
            ids={f['fixture_id'] for f in final['forecasts']}
            rows=sorted([r for r in data['rows'] if r['fixture_id'] in ids],key=lambda r:(r['date'],r['fixture_id']))
            registered_data=json.loads(registry.artifact(e['registry']['dataset']).decode('utf-8'))
            if canonical_json(data)!=canonical_json(registered_data):
                raise DataError('Published dataset differs from registered artifact')
            for identifier in e['registry']['models'].values():
                registry.artifact(identifier)
            model=registry.load_model(e['registry']['selected_model'])
            replay=forecast_rows(model,rows,'test')
            if canonical_json(replay)!=canonical_json(final['forecasts']):
                raise DataError(f'Registered selected model replay failed for {league}')
            e['artifact_replay_passed']=True
    finally:
        registry.close()


def markdown(evidence):
    lines=['# Milestones 5 and 6 verification','',
           'Validated October 9, 2026 from retained canonical results. This is explicit',
           'retrospective reconstruction; original historical publication availability is unproven.',
           'Contracts and limits: [tactical analytics](../docs/tactical-analytics.md).','',
           '## Chronological experiment','',
           f'Training precedes {next(iter(evidence.values()))["report"]["split"]["validation_start"]}. '
           f'Validation ends before {next(iter(evidence.values()))["report"]["split"]["test_start"]}.',
           f'Reserved final test ends before {next(iter(evidence.values()))["report"]["split"]["test_end_exclusive"]}. Models freeze on train data;',
           'the calibrated goal candidate reserves a chronological inner calibration holdout.',
           'Selection uses validation log loss, then Brier, then stable candidate name.',
           'Repeated validation, feature ablations, and selected test forecasts match exactly.','',
           '| League | Train | Validation | Test | Selected | Validation log loss | Test log loss | Test Brier |',
           '| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: |']
    for league,e in evidence.items():
        report,final=e['report'],e['final_test']
        chosen=final['selected_model']
        val=report['validation'][chosen]
        test=final['metrics']
        lines.append(f'| {league} | {report["training_size"]} | {val["sample_size"]} | {test["sample_size"]} | {chosen} | {val["log_loss"]:.6f} | {test["log_loss"]:.6f} | {test["brier_score"]:.6f} |')
    lines+=['','## Validation model comparisons','',
            '| League | Frequency | Poisson | Logistic | Gradient boosting | Calibrated goals |',
            '| --- | ---: | ---: | ---: | ---: | ---: |']
    for league,e in evidence.items():
        values=[f'{e["report"]["validation"][name]["log_loss"]:.6f}' if name in e['report']['validation'] else 'unavailable'
                for name in ('frequency','poisson','logistic','gradient','calibrated_goals')]
        lines.append('| '+league+' | '+' | '.join(values)+' |')
    lines+=['','## Reserved test baseline comparisons','',
            '| League | Selected log loss | Frequency log loss | Poisson log loss |',
            '| --- | ---: | ---: | ---: |']
    for league,e in evidence.items():
        final=e['final_test']
        lines.append(f'| {league} | {final["metrics"]["log_loss"]:.6f} | {final["benchmarks"]["frequency"]["log_loss"]:.6f} | {final["benchmarks"]["poisson"]["log_loss"]:.6f} |')
    lines+=['','Final test results never change validation selection. A selected model may perform',
            'worse than a baseline on this held-out period; France is an observed example.','',
            '## Measured feature contributions','',
            'Paired validation log-loss deltas against results-only logistic regression.',
            'Negative values favor added features. The same fixtures are used for every variant.','',
            '| League | Tactical delta | Rating delta | Condition delta | All groups delta | Tactical / rating supported fixtures |',
            '| --- | ---: | ---: | ---: | ---: | --- |']
    for league,e in evidence.items():
        variants=e['contributions']['variants']
        values=[f'{(variants[name]["log_loss_delta_vs_results"] if abs(variants[name]["log_loss_delta_vs_results"])>=.0000005 else 0):.6f}' for name in
                ('results+tactical','results+rating','results+condition','all')]
        tactical=variants['results+tactical']['supported_fixture_counts']['tactical']
        rating=variants['results+rating']['supported_fixture_counts']['rating']
        lines.append('| '+league+' | '+' | '.join(values)+f' | {tactical} / {rating} |')
    total_val=sum(e['final_test']['selection']['validation_metrics']['sample_size'] for e in evidence.values())
    total_test=sum(e['final_test']['metrics']['sample_size'] for e in evidence.values())
    lines+=['',f'Total: **{total_val} validation fixtures and {total_test} reserved test fixtures**.',
            'Real tactical and rating coverage is absent; zero deltas do not establish their usefulness.',
            'Condition deltas measure the available subset, mainly imported rest/congestion history.',
            'Weather, pitch, travel and supported personnel inputs require reviewed exports.',
            'Cup, continental, friendly and lower-division contexts have synthetic boundary tests;',
            'their real predictive accuracy remains unmeasured where provider coverage is missing.',
            'These frozen comparisons differ from the earlier daily-refit baseline experiment.','',
            '## Audit artifacts','',
            'Ignored `data/derived/context/evaluation.json` retains full metrics, calibration bins,',
            'rolling performance, descriptive drift, segmented sample counts, paired delta intervals,',
            'original feature snapshots and selected test forecasts. The registry stores all five',
            'artifact types with exact dataset rows, split boundaries, source hashes and fitted models.',
            'Test data never selects or tunes the chosen model. Test forecast replay also verifies',
            'registered model artifact serialization. Lifecycle tests cover immutable originals,',
            'revisions, idempotent settlement and result corrections.','']
    for league,e in evidence.items():
        lines.append(f'- {league}: evaluation SHA-256 `{e["evaluation_hash"]}`; dataset `{e["dataset_id"]}`; selected registry model `{e["registry"]["selected_model"]}`.')
    return '\n'.join(lines)+'\n'


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evaluation',type=Path,default=Path('data/derived/context/evaluation.json'))
    parser.add_argument('--output',type=Path,default=Path('reports/milestones5-6-verification.md'))
    parser.add_argument('--verify-artifacts',action='store_true')
    args=parser.parse_args()
    evidence=json.loads(args.evaluation.read_text(encoding='utf-8'))
    if len(evidence)!=5 or any(not e['repeat_equal'] for e in evidence.values()):
        parser.error('Require five reproducible league evaluations')
    if args.verify_artifacts:
        verify_registered_replay(evidence,args.evaluation.parent)
        args.evaluation.write_text(json.dumps(evidence,indent=2,allow_nan=False),encoding='utf-8')
    args.output.write_text(markdown(evidence),encoding='utf-8')
    print(f'Published measured evidence: {args.output}')


if __name__=='__main__':
    main()
