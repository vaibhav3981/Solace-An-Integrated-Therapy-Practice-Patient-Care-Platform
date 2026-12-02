import { useCallback, useEffect, useMemo, useState } from "react";
import { useAuth } from "../auth/AuthContext.jsx";
import AvailabilityEditor from "../components/AvailabilityEditor.jsx";
import TopBar from "../components/TopBar.jsx";
import { api } from "../lib/api.js";
import { formatApiError } from "../lib/errors.js";

const DIAGNOSES = ["ANXIETY", "DEPRESSION", "TRAUMA_PTSD", "OCD", "BIPOLAR", "OTHER"];
const emptyForm = { name: "", diagnosis_focus: "ANXIETY", therapist_id: "", weekly_slot: "", max_members: 8 };
const TABS = [
  ["existing", "Existing groups"],
  ["manual", "Manual management"],
  ["cohort", "Cohort formation"],
  ["runs", "Previous runs"],
];

export default function Groups() {
  const { user } = useAuth();
  const [groups, setGroups] = useState([]);
  const [therapists, setTherapists] = useState([]);
  const [patients, setPatients] = useState([]);
  const [members, setMembers] = useState([]);
  const [selectedGroup, setSelectedGroup] = useState(null);
  const [newMemberId, setNewMemberId] = useState("");
  const [form, setForm] = useState(emptyForm);
  const [showForm, setShowForm] = useState(false);
  const [activeTab, setActiveTab] = useState("existing");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [mutating, setMutating] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const nextGroups = await api.listGroups();
      setGroups(Array.isArray(nextGroups) ? nextGroups : []);
      if (user.role === "ADMIN") {
        const [nextTherapists, nextPatients] = await Promise.all([api.listTherapists(), api.listPatients()]);
        setTherapists(Array.isArray(nextTherapists) ? nextTherapists : []);
        setPatients(Array.isArray(nextPatients) ? nextPatients : []);
      } else {
        const nextPatients = await api.listPatients();
        setPatients(Array.isArray(nextPatients) ? nextPatients : []);
      }
    } catch (requestError) {
      setError(formatApiError(requestError, "Unable to load group therapy data."));
    } finally {
      setLoading(false);
    }
  }, [user.role]);

  useEffect(() => { load(); }, [load]);

  const patientNames = useMemo(() => Object.fromEntries(patients.map((patient) => [patient.id, patient.full_name])), [patients]);

  function openCreate() {
    setSelectedGroup(null);
    setForm(emptyForm);
    setShowForm(true);
    setActiveTab("manual");
  }

  async function openManage(group) {
    setSelectedGroup(group);
    setForm({ ...group, therapist_id: group.therapist_id || "", weekly_slot: group.weekly_slot || "" });
    setShowForm(false);
    setActiveTab("manual");
    setError("");
    try {
      const nextMembers = await api.listGroupMembers(group.id);
      setMembers(Array.isArray(nextMembers) ? nextMembers : []);
    } catch (requestError) {
      setError(formatApiError(requestError, "Unable to load group members."));
    }
  }

  async function saveGroup(event) {
    event.preventDefault();
    setMutating(true);
    setError("");
    setSuccess("");
    const payload = { ...form, therapist_id: form.therapist_id ? Number(form.therapist_id) : null, max_members: Number(form.max_members) };
    try {
      if (selectedGroup) {
        const updated = await api.updateGroup(selectedGroup.id, payload);
        setSelectedGroup(updated);
        setSuccess("Group details were updated.");
      } else {
        await api.createGroup(payload);
        setShowForm(false);
        setSuccess("The therapy group was created.");
      }
      await load();
    } catch (requestError) {
      setError(formatApiError(requestError, "Unable to save this group."));
    } finally {
      setMutating(false);
    }
  }

  async function addMember(event) {
    event.preventDefault();
    setMutating(true);
    try {
      await api.addGroupMember(selectedGroup.id, Number(newMemberId));
      setNewMemberId("");
      setMembers(await api.listGroupMembers(selectedGroup.id));
      setSuccess("Patient added to the group.");
    } catch (requestError) {
      setError(formatApiError(requestError, "Unable to add this patient."));
    } finally { setMutating(false); }
  }

  async function removeMember(patientId) {
    setMutating(true);
    try {
      await api.removeGroupMember(selectedGroup.id, patientId);
      setMembers(await api.listGroupMembers(selectedGroup.id));
      setSuccess("Patient removed from the group.");
    } catch (requestError) {
      setError(formatApiError(requestError, "Unable to remove this patient."));
    } finally { setMutating(false); }
  }

  async function removeGroup(group) {
    setMutating(true);
    try {
      await api.deleteGroup(group.id);
      if (selectedGroup?.id === group.id) setSelectedGroup(null);
      setSuccess("The empty group was deleted.");
      await load();
    } catch (requestError) {
      setError(formatApiError(requestError, "Unable to delete this group. Remove memberships first."));
    } finally { setMutating(false); }
  }

  const assignedPatientIds = new Set(members.map((member) => member.patient_id));
  const topAction = user.role === "ADMIN" && (
    <button className="btn btn-primary" type="button" onClick={showForm ? () => setShowForm(false) : openCreate}>{showForm ? "Cancel" : "+ Create group"}</button>
  );

  return (
    <>
      <TopBar title={user.role === "THERAPIST" ? "My groups" : "Group therapy"} action={topAction} />
      <div className="content">
        {user.role === "ADMIN" && <nav className="section-tabs" aria-label="Group therapy sections">{TABS.map(([id, label]) => <button key={id} type="button" className={activeTab === id ? "active" : ""} onClick={() => setActiveTab(id)}>{label}</button>)}</nav>}
        {error && <div className="form-error page-error" role="alert">{error}</div>}
        {success && <div className="success-panel" role="status">{success}</div>}

        {(user.role !== "ADMIN" || activeTab === "existing") && (
          <ExistingGroups groups={groups} loading={loading} user={user} mutating={mutating} onManage={openManage} onDelete={removeGroup} />
        )}
        {user.role === "THERAPIST" && selectedGroup && (
          <div className="card" style={{ marginTop: 18 }}>
            <div className="card-title">{selectedGroup.name} members · {members.length}</div>
            {members.length === 0 ? <p className="muted">No members yet.</p> : <ul className="member-list">{members.map((member) => <li key={member.id}><span>{patientNames[member.patient_id] || `Patient #${member.patient_id}`}</span></li>)}</ul>}
          </div>
        )}

        {user.role === "ADMIN" && activeTab === "manual" && (
          <>
            {showForm && <form className="card form-card" onSubmit={saveGroup}><div className="card-title">New therapy group</div><GroupFields form={form} setForm={setForm} therapists={therapists} /><button className="btn btn-primary" type="submit" disabled={mutating}>{mutating ? "Creating…" : "Create group"}</button></form>}
            {!showForm && !selectedGroup && <div className="card empty-state"><h3>Select or create a group</h3><p>Open Existing groups to manage membership, or create a new manual group.</p><button className="btn btn-primary" type="button" onClick={openCreate}>Create group</button></div>}
            {selectedGroup && <div className="grid grid-2"><form className="card" onSubmit={saveGroup}><div className="card-title">Edit {selectedGroup.name}</div><GroupFields form={form} setForm={setForm} therapists={therapists} /><button className="btn btn-primary" type="submit" disabled={mutating}>{mutating ? "Saving…" : "Save group"}</button></form><div className="card"><div className="card-title">Members · {members.length} / {selectedGroup.max_members}</div>{members.length === 0 ? <p className="muted">No members yet.</p> : <ul className="member-list">{members.map((member) => <li key={member.id}><span>{patientNames[member.patient_id] || `Patient #${member.patient_id}`}</span><button className="btn btn-ghost btn-small" type="button" disabled={mutating} onClick={() => removeMember(member.patient_id)}>Remove</button></li>)}</ul>}<form className="inline-form" onSubmit={addMember}><select required value={newMemberId} onChange={(event) => setNewMemberId(event.target.value)}><option value="">Add patient…</option>{patients.filter((patient) => !assignedPatientIds.has(patient.id)).map((patient) => <option key={patient.id} value={patient.id}>{patient.full_name}</option>)}</select><button className="btn btn-primary btn-small" type="submit" disabled={mutating}>Add</button></form></div></div>}
          </>
        )}

        {user.role === "ADMIN" && activeTab === "cohort" && <CohortFormation onCommitted={async () => { await load(); setSuccess("Selected cohort proposals committed successfully."); }} />}
        {user.role === "ADMIN" && activeTab === "runs" && <PreviousRuns />}
      </div>
    </>
  );
}

function ExistingGroups({ groups, loading, user, mutating, onManage, onDelete }) {
  return <div>{loading ? <div className="card"><p className="muted" role="status">Loading therapy groups…</p></div> : groups.length === 0 ? <div className="card empty-state"><img className="empty-mascot" src="/assets/solace/mascots/mascot-calm.svg" alt="" aria-hidden="true" /><h3>No groups yet</h3><p>{user.role === "THERAPIST" ? "You are not currently assigned to a therapy group." : "Create the first therapy group manually or form a cohort."}</p></div> : <div className="group-art-grid">{groups.map((group) => <article className="card group-art-card" key={group.id}><img src={groupArtwork(group.diagnosis_focus)} alt={`${friendlyDiagnosis(group.diagnosis_focus)} group illustration`} /><div className="group-art-body"><span className="eyebrow">{friendlyDiagnosis(group.diagnosis_focus)}</span><h2>{group.name}</h2><dl><div><dt>Weekly time</dt><dd>{group.weekly_slot?.replace("_", " · ") || "To be arranged"}</dd></div><div><dt>Capacity</dt><dd>Up to {group.max_members}</dd></div></dl><div className="button-row left"><button className="btn btn-primary btn-small" type="button" disabled={mutating} onClick={() => onManage(group)}>{user.role === "ADMIN" ? "Manage group" : "View members"}</button>{user.role === "ADMIN" && <button className="btn btn-ghost btn-small" type="button" disabled={mutating} onClick={() => onDelete(group)}>Delete</button>}</div></div></article>)}</div>}</div>;
}

const COHORT_NUMERIC_FIELDS = ["minimum_group_size", "maximum_group_size", "allowed_severity_distance", "max_therapist_groups"];

export function cohortPreviewPayload(parameters) {
  const payload = Object.fromEntries(COHORT_NUMERIC_FIELDS.map((key) => [key, Number(parameters[key])]));
  if (parameters.required_availability_set) payload.required_availability_set = parameters.required_availability_set;
  return payload;
}

export function CohortFormation({ onCommitted }) {
  const [parameters, setParameters] = useState({ minimum_group_size: 2, maximum_group_size: 8, allowed_severity_distance: 1, max_therapist_groups: 4, required_availability_set: "" });
  const [availabilitySets, setAvailabilitySets] = useState([]);
  const [preview, setPreview] = useState(null);
  const [selected, setSelected] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [commitMessage, setCommitMessage] = useState("");

  useEffect(() => {
    let active = true;
    api.listAvailabilitySets()
      .then((sets) => { if (active) setAvailabilitySets(Array.isArray(sets) ? sets : []); })
      .catch((requestError) => { if (active) setError(formatApiError(requestError, "Unable to load availability sets.")); });
    return () => { active = false; };
  }, []);

  async function createPreview(event) {
    event.preventDefault();
    setLoading(true); setError(""); setCommitMessage("");
    try {
      const result = await api.previewCohorts(cohortPreviewPayload(parameters));
      setPreview(result);
      setSelected(result.proposals.filter((proposal) => ["CREATE_NEW", "ADD_TO_EXISTING"].includes(proposal.final_action)).map((proposal) => proposal.proposal_id));
    } catch (requestError) { setError(formatApiError(requestError, "Unable to calculate a cohort preview.")); }
    finally { setLoading(false); }
  }

  async function commit() {
    setLoading(true); setError(""); setCommitMessage("");
    try {
      const result = await api.runCohortFormation({ preview_run_id: preview.run_id, proposal_ids: selected });
      setCommitMessage(`${result.proposals.length} cohort${result.proposals.length === 1 ? "" : "s"} committed in one transaction.`);
      setSelected([]);
      await onCommitted();
    } catch (requestError) { setError(`${formatApiError(requestError, "The cohort run was rolled back.")} No groups or memberships were committed.`); }
    finally { setLoading(false); }
  }

  function toggle(id) { setSelected((current) => current.includes(id) ? current.filter((value) => value !== id) : [...current, id]); }

  return <div className="cohort-workflow">
    <div className="clinical-boundary">Decision-support only. The compatibility matrix is a course-project configuration and requires clinical governance before production use. Hard consent, suitability, diagnosis, severity, capacity, and scheduling constraints are never relaxed.</div>
    <form className="card cohort-controls" onSubmit={createPreview}><div className="card-title">Cohort preview controls</div><div className="control-grid"><NumberField label="Minimum group size" field="minimum_group_size" min="2" max="20" value={parameters.minimum_group_size} setParameters={setParameters} /><NumberField label="Maximum group size" field="maximum_group_size" min="2" max="20" value={parameters.maximum_group_size} setParameters={setParameters} /><NumberField label="Allowed severity distance" field="allowed_severity_distance" min="0" max="2" value={parameters.allowed_severity_distance} setParameters={setParameters} /><div className="field"><label htmlFor="cohort-availability-set">Availability</label><select id="cohort-availability-set" value={parameters.required_availability_set} onChange={(event) => setParameters((current) => ({ ...current, required_availability_set: event.target.value }))}><option value="">Any shared slot</option>{availabilitySets.map((set) => <option key={set.key} value={set.key}>{set.label}</option>)}</select></div></div><button className="btn btn-primary" type="submit" disabled={loading}>{loading ? "Calculating…" : "Preview cohorts"}</button></form>
    {error && <div className="form-error" role="alert">{error}</div>}{commitMessage && <div className="success-panel" role="status">{commitMessage}</div>}
    {preview && <><div className="run-summary card"><strong>Preview #{preview.run_id}</strong><span>{preview.proposals.length} proposals</span><span>{preview.unmatched.length} unmatched</span><span>Overall quality {(preview.overall_quality_score * 100).toFixed(0)}%</span></div>{preview.proposals.length === 0 ? <div className="card empty-state"><h3>No valid cohorts formed</h3><p>Review the unmatched reasons below; hard constraints were not relaxed.</p></div> : <div className="cohort-grid">{preview.proposals.map((proposal) => <ProposalCard key={proposal.proposal_id} proposal={proposal} checked={selected.includes(proposal.proposal_id)} onToggle={() => toggle(proposal.proposal_id)} />)}</div>}<Unmatched rows={preview.unmatched} />{preview.proposals.some((proposal) => ["CREATE_NEW", "ADD_TO_EXISTING"].includes(proposal.final_action)) && <div className="commit-bar"><span>{selected.length} proposal(s) selected</span><button className="btn btn-primary" type="button" disabled={loading || selected.length === 0} onClick={commit}>{loading ? "Revalidating…" : "Commit selected cohorts"}</button></div>}</>}
  </div>;
}

function ProposalCard({ proposal, checked, onToggle }) {
  const summary = proposal.component_summary;
  const committable = ["CREATE_NEW", "ADD_TO_EXISTING"].includes(proposal.final_action);
  return <article className="card proposal-card"><img className="proposal-art" src={groupArtwork(proposal.diagnosis_focus)} alt="" aria-hidden="true" /><header><div><span className="eyebrow">{proposal.final_action === "ADD_TO_EXISTING" ? "Add to existing" : proposal.diagnosis_focus.replace("_", "/")}</span><h2>{proposal.proposed_group_name}</h2></div><strong className="quality-score">{(proposal.quality_score * 100).toFixed(0)}%</strong></header><dl><div><dt>Severity</dt><dd>{proposal.minimum_severity}–{proposal.maximum_severity}</dd></div><div><dt>Weekly slot</dt><dd>{proposal.selected_weekly_slot}</dd></div><div><dt>Therapist</dt><dd>{proposal.proposed_therapist_name || "No eligible therapist"}</dd></div><div><dt>Common availability</dt><dd>{proposal.common_availability.join(", ")}</dd></div></dl><div className="score-components"><span>Diagnosis {(summary.diagnosis * 100).toFixed(0)}%</span><span>Availability {(summary.availability * 100).toFixed(0)}%</span><span>Severity {(summary.severity * 100).toFixed(0)}%</span><span>Approach {(summary.care_approach * 100).toFixed(0)}%</span></div><h3>{proposal.final_action === "ADD_TO_EXISTING" ? "Patients to add" : "Members"}</h3><ul>{proposal.members.map((member) => <li key={member.patient_id}>{member.patient_name} <span>{(member.compatibility_contribution * 100).toFixed(0)}%</span></li>)}</ul><p className="muted">{proposal.explanation}</p>{committable ? <label className="commit-choice"><input type="checkbox" checked={checked} onChange={onToggle} /> Commit this proposal</label> : <div className="form-error">Unassigned proposal — cannot commit until an eligible therapist is available.</div>}</article>;
}

export function groupArtwork(diagnosis) {
  const key = String(diagnosis || "").toUpperCase();
  const file = key === "ANXIETY" ? "group-anxiety.svg" : key === "DEPRESSION" ? "group-depression.svg" : key === "OCD" ? "group-ocd.svg" : "group-generic.svg";
  return `/assets/solace/groups/${file}`;
}

function friendlyDiagnosis(value) { return String(value || "General support").replaceAll("_", " / ").toLowerCase().replace(/\b\w/g, (letter) => letter.toUpperCase()); }

function Unmatched({ rows }) {
  return <section className="card unmatched-panel"><div className="card-title">Unmatched and excluded patients</div>{rows.length === 0 ? <p className="muted">Every eligible patient is represented in an assigned proposal.</p> : <ul>{rows.map((row) => <li key={row.patient_id}><strong>{row.patient_name}</strong><span>{row.reasons.join("; ")}</span></li>)}</ul>}</section>;
}

function PreviousRuns() {
  const [runs, setRuns] = useState([]); const [loading, setLoading] = useState(true); const [error, setError] = useState("");
  useEffect(() => { api.listCohortRuns().then((value) => setRuns(Array.isArray(value) ? value : [])).catch((requestError) => setError(formatApiError(requestError))).finally(() => setLoading(false)); }, []);
  return <div className="card">{error && <div className="form-error" role="alert">{error}</div>}{loading ? <p className="muted" role="status">Loading cohort history…</p> : runs.length === 0 ? <div className="empty-state"><h3>No formation runs yet</h3><p>Previewed and committed runs will appear here.</p></div> : <table className="table"><thead><tr><th>Run</th><th>Type</th><th>Status</th><th>Quality</th><th>Created</th></tr></thead><tbody>{runs.map((run) => <tr key={run.id}><td>#{run.id}</td><td>{run.run_type}</td><td>{run.status}</td><td>{(run.overall_quality_score * 100).toFixed(0)}%</td><td>{new Date(run.created_at).toLocaleString()}</td></tr>)}</tbody></table>}</div>;
}

function NumberField({ label, field, value, setParameters, ...props }) { return <div className="field"><label>{label}</label><input required type="number" {...props} value={value} onChange={(event) => setParameters((current) => ({ ...current, [field]: event.target.value }))} /></div>; }

function GroupFields({ form, setForm, therapists }) {
  return <><div className="field"><label>Name</label><input required value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} /></div><div className="field"><label>Focus</label><select value={form.diagnosis_focus} onChange={(event) => setForm({ ...form, diagnosis_focus: event.target.value })}>{DIAGNOSES.map((diagnosis) => <option key={diagnosis}>{diagnosis}</option>)}</select></div><div className="field"><label>Therapist</label><select value={form.therapist_id} onChange={(event) => setForm({ ...form, therapist_id: event.target.value })}><option value="">Unassigned</option>{therapists.map((therapist) => <option key={therapist.id} value={therapist.id}>{therapist.full_name}</option>)}</select></div><AvailabilityEditor single label="Weekly slot" value={form.weekly_slot || ""} onChange={(value) => setForm({ ...form, weekly_slot: value })} /><div className="field"><label>Maximum members</label><input min="1" type="number" value={form.max_members} onChange={(event) => setForm({ ...form, max_members: event.target.value })} /></div></>;
}
