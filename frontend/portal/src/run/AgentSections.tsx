import type { ReactNode } from 'react'
import { ExpandableSection } from '@/shared/components/ExpandableSection'
import { coverageVariant, recencyVariant, supportVariant } from '@/shared/components/StatusBadge'
import type { Agent1Payload, Agent2AvPayload, Agent2MaPayload, AgentResult, ReviewRun, SupportLevel } from '../api/types'
import { Badge, Empty, ErrorBoundary, Notice, TableWrap } from '../components/ui'
import { AGENT_STATUS, humanise, type Tone } from '../lib/labels'
import { asNumber, asObj, asObjs, asText, asTexts, type Obj } from '../lib/read'

const SUPPORT_LABEL: Record<SupportLevel, string> = {
  strong: 'Strong support', moderate: 'Moderate support', weak: 'Weak support', none: 'No support',
}
const COVERED: Record<SupportLevel, { label: string; tone: Tone }> = {
  strong: { label: 'Yes', tone: 'strong' },
  moderate: { label: 'Partly', tone: 'moderate' },
  weak: { label: 'Weakly', tone: 'weak' },
  none: { label: 'No module', tone: 'weak' },
}
const COVERAGE_LABEL = { strong: 'Well covered', moderate: 'Partly covered', weak: 'Weakly covered', missing: 'Not covered' }
const COMPONENT_VERSION = 'phase2.agent2ma.components.v1'
const PRIORITY_TONE: Record<string, Tone> = { high: 'weak', medium: 'moderate', low: 'none' }

/**
 * When the AI service fails mid-evaluation the agents fill in a placeholder "weak" level with one of these
 * sentences (mirrors _NOT_ASSESSED in backend/app/persistence/findings.py). It must not read as a judgement.
 */
const NOT_ASSESSED = /^(\w+ ){1,3}could not be completed|^Alignment (assessment was )?not returned/
const Unassessed = () => <Badge label="Not assessed" tone="muted" />

const Support = ({ level, reasoning }: { level: SupportLevel; reasoning: string }) =>
  NOT_ASSESSED.test(reasoning) ? <Unassessed /> : <Badge label={SUPPORT_LABEL[level] ?? humanise(level)} tone={supportVariant(level)} />
const references = (indices: number[]) => (indices.length ? `References ${indices.map(i => `[${i}]`).join(', ')}` : 'No supporting references')

function Bullets({ items }: { items: string[] }) {
  return <ul className="bullets">{items.map((item, i) => <li key={i}>{item}</li>)}</ul>
}

function Sub({ title, empty, children }: { title: string; empty?: string; children?: ReactNode }) {
  return (
    <section className="sub">
      <h3>{title}</h3>
      {empty ? <Empty>{empty}</Empty> : children}
    </section>
  )
}

function Entry({ title, badge, children }: { title: ReactNode; badge?: ReactNode; children?: ReactNode }) {
  return (
    <li className="entry">
      <div className="split"><p className="entry-title grow wrap">{title}</p>{badge}</div>
      {children}
    </li>
  )
}

function Literature({ data }: { data: Agent1Payload }) {
  const { topic_analysis: topics, objective_alignment: objectives, research_gap: gap } = data
  const mapping = asObj(data.reference_mapping)
  const uncited = asObjs(mapping.uncited_references)
  const unmatched = asObjs(mapping.unmatched_citations)
  const total = asNumber(mapping.total_references)
  const cited = asNumber(mapping.total_cited)
  return (
    <>
      <Sub title="Objectives and the literature" empty={objectives.alignments.length ? undefined : 'No objectives were compared with the literature.'}>
        <ul className="plain-list">
          {objectives.alignments.map(a => (
            <Entry key={a.objective_index} title={`${a.objective_index}. ${a.objective_text}`} badge={<Support level={a.support_level} reasoning={a.reasoning} />}>
              <p>{a.reasoning}</p>
              <p className="small muted">{references(a.supporting_references)}</p>
            </Entry>
          ))}
        </ul>
      </Sub>
      <Sub title="Topic coverage" empty={topics.coverage.length ? undefined : 'No topics were identified.'}>
        <ul className="plain-list">
          {topics.coverage.map((t, i) => (
            <Entry key={i} title={t.topic} badge={NOT_ASSESSED.test(t.reasoning) ? <Unassessed /> : <Badge label={COVERAGE_LABEL[t.coverage_level] ?? humanise(t.coverage_level)} tone={coverageVariant(t.coverage_level)} />}>
              <p>{t.reasoning}</p>
              <p className="small muted">{references(t.supporting_references)}</p>
            </Entry>
          ))}
        </ul>
      </Sub>
      <Sub title="Research gaps">
        <ul className="plain-list">
          {gap.claimed_gap_assessment ? (
            <Entry title={<>Claimed in the report: {gap.claimed_gap_assessment.claimed_gap_text}</>} badge={<Support level={gap.claimed_gap_assessment.support_level} reasoning={gap.claimed_gap_assessment.reasoning} />}>
              <p>{gap.claimed_gap_assessment.reasoning}</p>
            </Entry>
          ) : <Entry title="The report does not state a research gap that could be assessed." />}
          {gap.derived_gaps.map((g, i) => (
            <Entry key={i} title={<>Suggested by the literature: {g.description}</>}>
              <p>{g.reasoning}</p>
              {(g.related_objectives.length > 0 || g.related_topics.length > 0) && (
                <p className="small muted">
                  {[g.related_objectives.length && `Objectives ${g.related_objectives.join(', ')}`, g.related_topics.length && `Topics: ${g.related_topics.join(', ')}`]
                    .filter(Boolean).join(' · ')}
                </p>
              )}
            </Entry>
          ))}
        </ul>
      </Sub>
      <Sub title="Recommendations" empty={data.recommendations.length ? undefined : 'No recommendations were made.'}>
        <ul className="plain-list">
          {data.recommendations.map((r, i) => (
            <Entry key={i} title={r.issue_summary} badge={<Badge label={`${humanise(r.priority)} priority`} tone={PRIORITY_TONE[r.priority] ?? 'muted'} />}>
              <p>{r.why_it_matters}</p>
              <p><strong>Suggested action:</strong> {r.suggested_action}</p>
            </Entry>
          ))}
        </ul>
      </Sub>
      <Sub title={`Papers (${data.paper_analyses.length})`} empty={data.paper_analyses.length ? undefined : 'No papers were analysed.'}>
        {data.paper_analyses.map(p => {
          const meta = asObj(p.metadata)
          const about = [asTexts(meta.authors).join(', '), asText(meta.venue), asText(meta.year)].filter(Boolean).join(' · ')
          return (
            <ExpandableSection key={p.reference_index} level="sub" title={`[${p.reference_index}] ${asText(meta.title) || p.reference_raw_text}`}
              subtitle={about || undefined} badge={p.relevance ? <Support level={p.relevance.support_level} reasoning={p.relevance.reasoning} /> : <Unassessed />}>
              <div className="stack">
                {p.relevance && <p><strong>Relevance:</strong> {p.relevance.reasoning}</p>}
                {p.contribution?.contribution && <p><strong>Contribution{p.contribution.is_inferred && ' (inferred)'}:</strong> {p.contribution.contribution}</p>}
                {p.contribution?.limitation && <p><strong>Limitation:</strong> {p.contribution.limitation}</p>}
                {p.contribution?.relevance_to_project && <p><strong>Use to this project:</strong> {p.contribution.relevance_to_project}</p>}
                {p.recency && <p><Badge label={humanise(p.recency.category)} tone={recencyVariant(p.recency.category)} /> {p.recency.reasoning}</p>}
                {meta.retrieval_success === false && <p className="small muted">Publication details could not be retrieved, so this is based on the reference text.</p>}
                <p className="small muted">{p.reference_raw_text}</p>
              </div>
            </ExpandableSection>
          )
        })}
      </Sub>
      <Sub title="Citations and reference list">
        <p>
          {total === null ? 'The reference list was not summarised.' : `${cited ?? 0} of ${total} listed references are cited in the survey.`}
          {!uncited.length && !unmatched.length && total !== null && ' No unmatched citations were found.'}
        </p>
        {uncited.length > 0 && <><h4>Listed but never cited</h4><Bullets items={uncited.map(r => [asText(r.index) && `[${asText(r.index)}]`, asText(r.raw_text)].filter(Boolean).join(' '))} /></>}
        {unmatched.length > 0 && <><h4>Cited but missing from the reference list</h4><Bullets items={unmatched.map(c => [asText(c.raw_citation), asText(c.surrounding_context)].filter(Boolean).join(': '))} /></>}
      </Sub>
      {data.analysis_warnings.length > 0 && <Sub title="Limits of this evaluation"><Bullets items={data.analysis_warnings} /></Sub>}
    </>
  )
}

const DIAGRAM_STATUS: Record<string, { label: string; tone: Tone }> = {
  consistent: { label: 'Consistent with the report', tone: 'strong' },
  inconsistent: { label: 'Inconsistent with the report', tone: 'weak' },
  insufficient_evidence: { label: 'Not enough evidence', tone: 'warn' },
  llm_error: { label: 'Could not be verified', tone: 'weak' },
}

/** Words rather than numbers: this describes how readable the image was, not how good the work is. */
function readability(value: unknown): string {
  const n = asNumber(value)
  return n === null ? 'not measured' : n >= 0.75 ? 'clear' : n >= 0.5 ? 'fair' : 'poor'
}

function Pairs({ title, note, items, name, detail }: { title: string; note?: string; items: Obj[]; name: (o: Obj) => string; detail: string }) {
  if (!items.length) return null
  return (
    <div className="pairs">
      <h4>{title} ({items.length})</h4>
      {note && <p className="small muted">{note}</p>}
      <ul className="bullets">
        {items.map((item, i) => <li key={i}><strong>{name(item) || 'Unnamed'}</strong>{asText(item[detail]) && <>: {asText(item[detail])}</>}</li>)}
      </ul>
    </div>
  )
}

function Diagram({ data, number }: { data: Obj; number: number }) {
  const candidate = asObj(data.diagram_candidate)
  const check = asObj(data.verification)
  const evidence = asObj(data.evidence)
  const quality = asObj(evidence.evidence_quality)
  const status = asText(check.status)
  const technicalError = asText(check.llm_error)
  const labels = new Map(asObjs(evidence.components).map(c => [asText(c.id), asText(c.raw_text)]))
  const inDiagram = (id: string) => labels.get(id) || id
  const uncertain = asTexts(check.uncertain_findings)
  const warnings = [...asTexts(evidence.extraction_warnings), ...asTexts(data.analysis_warnings)]
  const page = asText(candidate.page)
  // The AI sometimes calls a diagram consistent and still lists components it lacks.
  const incomplete = status === 'consistent' && asObjs(check.potentially_missing).length > 0

  return (
    <ExpandableSection level="sub" defaultOpen title={`Diagram ${number}${page && ` (page ${page})`}`} subtitle={asText(candidate.caption).replace(/\s+/g, ' ').replace(/^(\w+\.? \d+[.:]?\s+)(?:\1)+/i, "$1") || undefined}
      badge={<Badge {...(incomplete ? { label: 'Components missing', tone: 'moderate' } : DIAGRAM_STATUS[status] ?? { label: 'Status not recorded', tone: 'muted' })} />}>
      <div className="stack">
        {(technicalError || status === 'llm_error') && (
          <Notice tone="error" title="This diagram could not be verified">
            A technical error stopped the check. It is not a finding about the architecture.
            {technicalError && <details><summary>Technical details</summary><p className="small prewrap">{technicalError}</p></details>}
          </Notice>
        )}
        {asText(candidate.detection_status) === 'uncertain' && <Notice tone="warn">It is uncertain whether this figure is an architecture diagram.</Notice>}
        {asText(check.status_reasoning) && <p>{asText(check.status_reasoning)}</p>}
        <Pairs title="Matched components" items={asObjs(check.matched_components).filter(m => asText(m.diagram_component))} detail="reasoning" name={m => {
          const [name, label] = [asText(m.paper_name), inDiagram(asText(m.diagram_component))]
          return label.toLowerCase() === name.toLowerCase() ? name : `${name} (in the diagram: ${label})`
        }} />
        <Pairs title="Potentially missing from the diagram" items={asObjs(check.potentially_missing)} detail="reasoning" name={m => asText(m.component)}
          note="Described in the report but not detected in the image. The label may simply have been unreadable." />
        <Pairs title="In the diagram but not described" items={asObjs(check.potentially_extra)} detail="reasoning" name={m => asText(m.text) || inDiagram(asText(m.component))} />
        <Pairs title="Relationships" items={asObjs(check.relationship_findings)} detail="evidence" name={m => asText(m.finding)} />
        {uncertain.length > 0 && <div className="pairs"><h4>Uncertain</h4><Bullets items={uncertain} /></div>}
        <div className="pairs">
          <h4>Evidence quality</h4>
          <p>{asText(check.evidence_assessment) || 'No assessment was recorded.'}</p>
          {Object.keys(quality).length > 0 && (
            <p className="small muted">
              Image readability: text {readability(quality.ocr)}, components {readability(quality.components)}, connections {readability(quality.connectivity)}.
            </p>
          )}
          {warnings.length > 0 && <Bullets items={warnings} />}
        </div>
      </div>
    </ExpandableSection>
  )
}

function Architecture({ data }: { data: Agent2AvPayload }) {
  return (
    <>
      {data.diagram_analyses.length
        ? data.diagram_analyses.map((d, i) => <Diagram key={i} data={asObj(d)} number={i + 1} />)
        : <Empty>No architecture diagram was analysed in this report.</Empty>}
      {data.pipeline_warnings.length > 0 && <Sub title="Limits of this evaluation"><Bullets items={data.pipeline_warnings} /></Sub>}
    </>
  )
}

/** `byComponent`: modules were compared with the diagram's components, which take the place of objectives. */
function ModuleAlignment({ data, byComponent }: { data: Agent2MaPayload; byComponent: boolean }) {
  // The name may be followed by ": description".
  const moduleName = (index: number) => data.modules[index - 1]?.split(': ')[0] ?? `Module ${index}`
  const used = new Set(data.alignments.flatMap(a => a.supporting_modules))
  const unplaced = byComponent ? data.modules.map((_, i) => i + 1).filter(i => !used.has(i)) : data.unmatched_modules
  return (
    <>
      {data.alignments.length ? (
        <TableWrap label={`${byComponent ? 'Components' : 'Objectives'} and modules`}>
          <table>
            <thead><tr><th scope="col">{byComponent ? 'Architecture component' : 'Objective'}</th><th scope="col">{byComponent ? 'Covered' : 'Support'}</th><th scope="col">Modules</th><th scope="col">Reasoning</th></tr></thead>
            <tbody>
              {data.alignments.map(a => (
                <tr key={a.objective_index}>
                  <td>{a.objective_index}. {a.objective_text}</td>
                  <td>
                    {byComponent && !NOT_ASSESSED.test(a.reasoning)
                      ? <Badge {...COVERED[a.support_level]} />
                      : <Support level={a.support_level} reasoning={a.reasoning} />}
                  </td>
                  <td>{a.supporting_modules.length ? <ul>{a.supporting_modules.map(m => <li key={m}>{moduleName(m)}</li>)}</ul> : 'None'}</td>
                  <td className="reasoning-cell">{a.reasoning}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableWrap>
      ) : <Empty>Nothing was compared with the modules.</Empty>}
      <Sub title={byComponent ? 'Modules missing from the diagram' : 'Modules that serve no stated objective'}
        empty={unplaced.length ? undefined : !data.modules.length ? 'No modules were identified in the report.'
          : byComponent ? 'Every module belongs to a component in the diagram.' : 'Every module supports at least one objective.'}>
        <Bullets items={unplaced.map(moduleName)} />
      </Sub>
      {data.analysis_warnings.length > 0 && <Sub title="Limits of this evaluation"><Bullets items={data.analysis_warnings} /></Sub>}
    </>
  )
}

const OUTCOME: Partial<Record<string, { tone: 'info' | 'warn' | 'error'; title: string }>> = {
  partial: { tone: 'warn', title: 'Only part of this evaluation finished' },
  needs_manual_verification: { tone: 'warn', title: 'Faculty should check this part manually' },
  failed: { tone: 'error', title: 'This evaluation failed' },
  skipped_missing_inputs: { tone: 'warn', title: 'Skipped because a required section was not found' },
  not_applicable: { tone: 'info', title: 'Not part of this check' },
}

function AgentSection<P>({ title, result, open, children }: { title: string; result: AgentResult<P> | null; open: boolean; children: (payload: P) => ReactNode }) {
  const status = result && !result.applicable ? 'not_applicable' : result?.status
  const badge = status ? AGENT_STATUS[status] : { label: 'No result', tone: 'weak' as const }
  const outcome = status ? OUTCOME[status] : { tone: 'error' as const, title: 'No result was recorded for this evaluation' }
  // Failed or skipped checks can still carry an empty payload, which must not read as "nothing wrong".
  const payload = status && status !== 'failed' && status !== 'skipped_missing_inputs' && status !== 'not_applicable' ? result?.payload : null
  return (
    <ExpandableSection title={title} badge={<Badge {...badge} />} defaultOpen={open || outcome !== undefined}>
      <ErrorBoundary label={title}>
        {outcome && <Notice tone={outcome.tone} title={outcome.title}>{result?.reason}</Notice>}
        {!outcome && result?.reason && <p className="muted">{result.reason}</p>}
        {!!result?.warnings.length && <Sub title="Notes"><Bullets items={result.warnings} /></Sub>}
        {payload ? children(payload) : !outcome && <Notice tone="warn">No details were stored for this evaluation.</Notice>}
      </ErrorBoundary>
    </ExpandableSection>
  )
}

export function AgentSections({ run }: { run: ReviewRun }) {
  const open = run.kind !== 'full'
  return (
    <section className="agents" aria-labelledby="evaluations-heading">
      <h2 id="evaluations-heading">Details</h2>
      {run.kind !== 'architecture' && (
        <AgentSection title="Literature survey" result={run.agent1} open={open}>{p => <Literature data={p} />}</AgentSection>
      )}
      {run.kind !== 'literature' && (
        <>
          <AgentSection title="Module alignment" result={run.agent2_ma} open={open}>
            {p => <ModuleAlignment data={p} byComponent={run.agent2_ma?.payload_schema_version === COMPONENT_VERSION} />}
          </AgentSection>
          <AgentSection title="Architecture diagram" result={run.agent2_av} open={open}>{p => <Architecture data={p} />}</AgentSection>
        </>
      )}
    </section>
  )
}
