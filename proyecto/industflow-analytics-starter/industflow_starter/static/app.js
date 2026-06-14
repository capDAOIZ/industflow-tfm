const $ = id => document.getElementById(id);
const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let sessionId = localStorage.getItem("mip-chat-session");
let activeRunId = null;
let detailStack = [];
let activeView = "ask";
let isAsking = false;
let detailTrigger = null;

const copy = {
  en: {
    title:"Ask your production data", body:"Answers use approved read-only tools. Technical evidence remains available without obscuring the conclusion.",
    suggestions:["Where are we losing the most production?","Compare rework by station last week with the previous period","Compare shift 3 performance on Line 2 this month with the previous period","Show the main failures","Show unstable cycle times","What findings are open?","Show recent investigations","Does the system audit pass?"],
    technical:"View technical evidence", limitations:"Limitations", investigating:"Start investigation?", details:"View details", askFinding:"Ask about this finding", investigate:"Investigate finding", verify:"Verify integrity", askReport:"Ask about this report", related:"Related findings", investigations:"Investigations", recommendations:"Recommendations", history:"Detection history", location:"Location and period", integrity:"Integrity", verified:"Verified", back:"Back", investigationSummary:"The investigation produced structured, auditable evidence. Its hypotheses still require operational validation and do not prove causality.", placeholder:"Where are we losing the most production?", composerNote:"Approved read-only tools · Evidence remains auditable"
  },
  es: {
    title:"Pregunta a tus datos de producción", body:"Las respuestas usan herramientas aprobadas de solo lectura. La evidencia técnica sigue disponible sin ocultar la conclusión.",
    suggestions:["¿Dónde perdemos más producción?","Compara el retrabajo por estación de la última semana con el periodo anterior","Compara el rendimiento del turno 3 en Línea 2 este mes con el periodo anterior","Muestra los principales fallos","Muestra tiempos de ciclo inestables","¿Qué hallazgos están abiertos?","Muestra investigaciones recientes","¿Pasa la auditoría del sistema?"],
    technical:"Ver evidencia técnica", limitations:"Limitaciones", investigating:"¿Iniciar investigación?", details:"Ver detalles", askFinding:"Preguntar sobre este hallazgo", investigate:"Investigar hallazgo", verify:"Verificar integridad", askReport:"Preguntar sobre este informe", related:"Hallazgos relacionados", investigations:"Investigaciones", recommendations:"Recomendaciones", history:"Historial de detección", location:"Ubicación y periodo", integrity:"Integridad", verified:"Verificada", back:"Atrás", investigationSummary:"La investigación produjo evidencia estructurada y auditable. Sus hipótesis todavía requieren validación operativa y no demuestran causalidad.", placeholder:"¿Dónde estamos perdiendo más producción?", composerNote:"Herramientas aprobadas de solo lectura · Evidencia auditable"
  }
};

Object.assign(copy.en,{
  skip:"Skip to content",brandSubtitle:"Production intelligence",navAsk:"Ask",navPriority:"Priority",navMemory:"Auditable Memory",navWorkforce:"Workforce Context",navFilters:"Visible Filters",askEyebrow:"SAFE CONVERSATIONAL ANALYTICS",trustLocal:"Local AI",trustReadonly:"Read-only analytics",trustEvidence:"Auditable evidence",priorityEyebrow:"PRIORITY",priorityTitle:"Open findings",priorityBody:"Review the production issues that currently deserve attention.",prioritySort:"Sorted by operational priority",memoryEyebrow:"AUDITABLE MEMORY",memoryTitle:"Reports and evidence",memoryBody:"Trace findings, investigations and verified operational reports.",memoryIntegrity:"Integrity verification enabled",workforceEyebrow:"HUMAN CONTEXT INTELLIGENCE",workforceTitle:"Workforce Context",workforceBody:"Review synthetic, pseudonymous support signals and intervention follow-up.",workforceSynthetic:"Synthetic demo data only",contextNotJudgement:"Context, not judgement",workforceWarning:"These signals identify contexts worth investigating. They do not measure individual capability or prove causality.",contextSignals:"Context signals",sufficientOnly:"Sufficient evidence only",interventionFollowup:"Intervention follow-up",beforeAfter:"Comparable before and after",filtersEyebrow:"VISIBLE FILTERS",filtersTitle:"Analysis scope",filtersBody:"These filters are applied to your next questions in Ask.",clearFilters:"Clear filters",startDate:"Start date",endDate:"End date",shift:"Shift",lineId:"Line ID",stationId:"Station ID",any:"Any",returnAsk:"Return to Ask",footerSubtitle:"Local, explainable production analytics",footerReadonly:"Read-only by design",footerEvidence:"Evidence preserved",footerOffline:"Offline capable",findings:"findings",recommendationCount:"recommendations",samples:"samples",retry:"retry",syntheticProfiles:"Synthetic profiles",contextEvents:"Context events",openSignals:"Open context signals",interventionsLabel:"Interventions",noSignals:"No workforce context signals with sufficient evidence.",noInterventions:"No intervention follow-up is available.",ready:"ready",fallback:"fallback",line:"Line",station:"Station",step:"Step",start:"Start",end:"End",first:"First",last:"Last",timesDetected:"Times detected",showing:"Showing",of:"of",facts:"Facts",toolRuns:"Tool runs",hypotheses:"Hypotheses",openSourceFinding:"Open source finding",sufficientEvidence:"Sufficient evidence",insufficientEvidence:"Insufficient evidence",askAssistant:"Ask the assistant",requiredInterpretation:"Required interpretation",requiredInterpretationBody:"Validate product mix, assignment, station conditions, process and support needs before acting.",nonCausal:"Non-causal comparison",nonCausalBody:"An observed change does not prove the intervention caused it.",beforeSamples:"Before samples",afterSamples:"After samples",beforeRetry:"Before retry",afterRetry:"After retry",comparableOperators:"Comparable operators",retryRate:"Retry rate",failureRate:"Failure rate",contextWorthReview:"This synthetic, pseudonymous context is worth operational review. It does not prove a cause or measure individual capability.",beforeAfterLead:"Comparable synthetic operations before and after the support intervention.",productionContext:"Comparable production context",multipleOperators:"Multiple pseudonymous operators",supportIntervention:"Support intervention",retryChange:"retry change",unable:"Unable to complete the action"
});
Object.assign(copy.es,{
  skip:"Saltar al contenido",brandSubtitle:"Inteligencia de producción",navAsk:"Preguntar",navPriority:"Prioridad",navMemory:"Memoria auditable",navWorkforce:"Contexto laboral",navFilters:"Filtros visibles",askEyebrow:"ANÁLISIS CONVERSACIONAL SEGURO",trustLocal:"IA local",trustReadonly:"Análisis de solo lectura",trustEvidence:"Evidencia auditable",priorityEyebrow:"PRIORIDAD",priorityTitle:"Hallazgos abiertos",priorityBody:"Revisa los problemas de producción que requieren atención.",prioritySort:"Ordenados por prioridad operativa",memoryEyebrow:"MEMORIA AUDITABLE",memoryTitle:"Informes y evidencia",memoryBody:"Consulta hallazgos, investigaciones e informes operativos verificados.",memoryIntegrity:"Verificación de integridad activa",workforceEyebrow:"INTELIGENCIA DE CONTEXTO HUMANO",workforceTitle:"Contexto laboral",workforceBody:"Revisa señales sintéticas seudónimas de apoyo y seguimiento de intervenciones.",workforceSynthetic:"Solo datos sintéticos de demostración",contextNotJudgement:"Contexto, no evaluación",workforceWarning:"Estas señales identifican contextos que conviene investigar. No miden la capacidad individual ni demuestran causalidad.",contextSignals:"Señales de contexto",sufficientOnly:"Solo evidencia suficiente",interventionFollowup:"Seguimiento de intervenciones",beforeAfter:"Comparación antes y después",filtersEyebrow:"FILTROS VISIBLES",filtersTitle:"Alcance del análisis",filtersBody:"Estos filtros se aplicarán a tus próximas preguntas.",clearFilters:"Limpiar filtros",startDate:"Fecha inicial",endDate:"Fecha final",shift:"Turno",lineId:"ID de línea",stationId:"ID de estación",any:"Cualquiera",returnAsk:"Volver a Preguntar",footerSubtitle:"Análisis de producción local y explicable",footerReadonly:"Solo lectura por diseño",footerEvidence:"Evidencia conservada",footerOffline:"Funciona sin conexión",findings:"hallazgos",recommendationCount:"recomendaciones",samples:"muestras",retry:"reintento",syntheticProfiles:"Perfiles sintéticos",contextEvents:"Eventos de contexto",openSignals:"Señales de contexto abiertas",interventionsLabel:"Intervenciones",noSignals:"No hay señales de contexto con evidencia suficiente.",noInterventions:"No hay seguimiento de intervenciones disponible.",ready:"listo",fallback:"respaldo",line:"Línea",station:"Estación",step:"Operación",start:"Inicio",end:"Fin",first:"Primera detección",last:"Última detección",timesDetected:"Veces detectado",showing:"Mostrando",of:"de",facts:"Hechos",toolRuns:"Herramientas ejecutadas",hypotheses:"Hipótesis",openSourceFinding:"Abrir hallazgo de origen",sufficientEvidence:"Evidencia suficiente",insufficientEvidence:"Evidencia insuficiente",askAssistant:"Preguntar al asistente",requiredInterpretation:"Interpretación requerida",requiredInterpretationBody:"Valida la mezcla de productos, asignación, condiciones de estación, proceso y necesidades de apoyo antes de actuar.",nonCausal:"Comparación no causal",nonCausalBody:"Un cambio observado no demuestra que la intervención lo haya causado.",beforeSamples:"Muestras anteriores",afterSamples:"Muestras posteriores",beforeRetry:"Reintentos anteriores",afterRetry:"Reintentos posteriores",comparableOperators:"Operadores comparables",retryRate:"Tasa de reintentos",failureRate:"Tasa de fallos",contextWorthReview:"Este contexto sintético y seudónimo merece revisión operativa. No demuestra una causa ni mide la capacidad individual.",beforeAfterLead:"Operaciones sintéticas comparables antes y después de la intervención de apoyo.",productionContext:"Contexto de producción comparable",multipleOperators:"Varios operadores seudónimos",supportIntervention:"Intervención de apoyo",retryChange:"cambio en reintentos",unable:"No se pudo completar la acción"
});
Object.assign(copy.en,{actionPlans:"Action plans",actionPlansBody:"Confirmed and auditable operational follow-up",createActionPlan:"Create action plan",planProposal:"Proposed operational plan",ownerRole:"Responsible role",objective:"Objective",baseline:"Baseline",target:"Target",validatePlan:"Validate now",startPlan:"Start plan",completePlan:"Complete plan",dismissPlan:"Dismiss plan",noActionPlans:"No confirmed action plans yet.",confirmPlan:"Create this auditable action plan?",confirmComplete:"Complete this plan after reviewing its validation?",lastValidation:"Latest validation"});
Object.assign(copy.es,{actionPlans:"Planes operativos",actionPlansBody:"Seguimiento operativo confirmado y auditable",createActionPlan:"Crear plan operativo",planProposal:"Plan operativo propuesto",ownerRole:"Rol responsable",objective:"Objetivo",baseline:"Línea base",target:"Objetivo medible",validatePlan:"Validar ahora",startPlan:"Iniciar plan",completePlan:"Completar plan",dismissPlan:"Descartar plan",noActionPlans:"Todavía no hay planes operativos confirmados.",confirmPlan:"¿Crear este plan operativo auditable?",confirmComplete:"¿Completar este plan tras revisar su validación?",lastValidation:"Última validación"});
Object.assign(copy.en,{incidents:"Incidents",individualEvidence:"Individual evidence",statusLabel:"Status",incidentSignals:"linked signals",correlatedIncident:"Correlated incident",singleSignalIncident:"Single-signal incident",groupingReason:"Why these signals were grouped",suggestedRelations:"Suggested relations (not confirmed)",investigateIncident:"Investigate incident",createIncidentPlan:"Create incident action plan",validateIncident:"Validate incident plan",resolveIncident:"Resolve incident",confirmIncidentPlan:"Create this incident action plan?",confirmResolveIncident:"Resolve this incident after reviewing validated evidence?",noIncidents:"No operational incidents available."});
Object.assign(copy.es,{incidents:"Incidentes",individualEvidence:"Evidencia individual",statusLabel:"Estado",incidentSignals:"señales vinculadas",correlatedIncident:"Incidente correlacionado",singleSignalIncident:"Incidente de una señal",groupingReason:"Por qué se agruparon estas señales",suggestedRelations:"Relaciones sugeridas (no confirmadas)",investigateIncident:"Investigar incidente",createIncidentPlan:"Crear plan del incidente",validateIncident:"Validar plan del incidente",resolveIncident:"Resolver incidente",confirmIncidentPlan:"¿Crear este plan operativo para el incidente?",confirmResolveIncident:"¿Resolver este incidente tras revisar la evidencia validada?",noIncidents:"No hay incidentes operativos disponibles."});
Object.assign(copy.en,{severityLabel:"Severity"});Object.assign(copy.es,{severityLabel:"Severidad"});
Object.assign(copy.en,{relationReason:"Possible connection",unconfirmed:"Unconfirmed"});
Object.assign(copy.es,{relationReason:"Posible relación",unconfirmed:"No confirmada"});
Object.assign(copy.en,{priorityTitle:"Operational incidents",priorityBody:"Review correlated operational situations and their original evidence."});
Object.assign(copy.es,{priorityTitle:"Incidentes operativos",priorityBody:"Revisa situaciones operativas correlacionadas y su evidencia original."});

async function json(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}
const lang = () => $("language").value;
const t = key => copy[lang()][key];
function applyTranslations(){
  document.querySelectorAll("[data-i18n]").forEach(x=>{const value=t(x.dataset.i18n);if(value)x.textContent=value;});
  document.querySelectorAll("[data-i18n-placeholder]").forEach(x=>{const value=t(x.dataset.i18nPlaceholder);if(value)x.placeholder=value;});
  document.querySelector(".main-nav")?.setAttribute("aria-label",lang()==="es"?"Navegación principal":"Main navigation");
}
const dateText = value => {
  const raw=value?.$date||value;
  if(!raw)return"—";
  const parsed=new Date(raw);
  return Number.isNaN(parsed.getTime())?String(raw):parsed.toLocaleString(lang()==="es"?"es-ES":"en-GB");
};
const valueText = metric => `${metric.value}${metric.unit==="percent"?"%":metric.unit==="minutes"?" min":metric.unit==="seconds"?" s":""}`;
const presentationTerms = {
  en: {
    metrics:{shareOfLoss:"Share of production losses",creatingFulfillment:"Production target achieved",packingFulfillment:"Finished-output target achieved",failedSteps:"Failed operations",reworkRate:"Repeated-work rate",tailRatio:"Cycle-time tail ratio",retryRate:"Retry rate",retryRateDelta:"Retry-rate change",failureRate:"Failure rate",lossCount:"Production losses",created:"Created output",finished:"Finished output"},
    roles:{production_owner:"Production owner",quality:"Quality",maintenance:"Maintenance",process_engineering:"Process engineering",training_support:"Training support"},
    states:{open:"Open",in_progress:"In progress",validation_pending:"Validation pending",completed:"Completed",dismissed:"Dismissed",new:"New",investigating:"Investigating",acting:"Action in progress",monitoring:"Monitoring",resolved:"Resolved",improved:"Improved",unchanged:"Unchanged",worsened:"Worsened",insufficient_evidence:"Insufficient evidence",correlated:"Correlated incident",single_signal:"Single-signal incident"},
    directions:{higher:"Increase by at least",lower:"Reduce by at least",maintain:"Maintain within"},
    validations:"Validations",signalTypes:"Signal types",historyEvents:"History events",confidence:"confidence"
  },
  es: {
    metrics:{shareOfLoss:"Proporción de pérdidas de producción",creatingFulfillment:"Objetivo de producción alcanzado",packingFulfillment:"Objetivo de producción final alcanzado",failedSteps:"Operaciones fallidas",reworkRate:"Tasa de trabajo repetido",tailRatio:"Relación de cola del tiempo de ciclo",retryRate:"Tasa de reintentos",retryRateDelta:"Cambio en la tasa de reintentos",failureRate:"Tasa de fallos",lossCount:"Pérdidas de producción",created:"Producción creada",finished:"Producción finalizada"},
    roles:{production_owner:"Responsable de producción",quality:"Calidad",maintenance:"Mantenimiento",process_engineering:"Ingeniería de procesos",training_support:"Apoyo formativo"},
    states:{open:"Abierto",in_progress:"En progreso",validation_pending:"Validación pendiente",completed:"Completado",dismissed:"Descartado",new:"Nuevo",investigating:"En investigación",acting:"Acción en progreso",monitoring:"En seguimiento",resolved:"Resuelto",improved:"Mejorado",unchanged:"Sin cambios",worsened:"Empeorado",insufficient_evidence:"Evidencia insuficiente",correlated:"Incidente correlacionado",single_signal:"Incidente de una señal"},
    directions:{higher:"Aumentar al menos",lower:"Reducir al menos",maintain:"Mantener dentro de"},
    validations:"Validaciones",signalTypes:"Tipos de señal",historyEvents:"Eventos del historial",confidence:"confianza"
  }
};
const percentageMetrics = new Set(["shareOfLoss","creatingFulfillment","packingFulfillment","reworkRate","retryRate","retryRateDelta","failureRate","failureDelta","retryDelta"]);
const readableWords = value => String(value??"").replace(/([a-z0-9])([A-Z])/g,"$1 $2").replaceAll("_"," ").replace(/\s+/g," ").trim().replace(/\b\w/g,letter=>letter.toUpperCase());
const metricLabel = key => presentationTerms[lang()].metrics[key]||readableWords(key);
const roleLabel = key => presentationTerms[lang()].roles[key]||readableWords(key);
const stateLabel = key => presentationTerms[lang()].states[key]||readableWords(key);
const directionLabel = key => presentationTerms[lang()].directions[key]||readableWords(key);
function metricPresentation(metric,value){
  const numeric=Number(value);
  if(!Number.isFinite(numeric))return{label:metricLabel(metric),value:value??"—"};
  if(percentageMetrics.has(metric))return{label:metricLabel(metric),value:Math.round(numeric*1000)/10,unit:"percent"};
  return{label:metricLabel(metric),value:Math.round(numeric*100)/100};
}
const validationValues = (metric,baseline,current) => {
  const before=metricPresentation(metric,baseline),after=metricPresentation(metric,current);
  return `${valueText(before)} → ${valueText(after)}`;
};
const investigationNarrative = value => {
  const narrative=String(value||"");
  const looksSpanish=/\b(la|las|investigación|encontró|resultados|herramientas|hipótesis|requieren|causalidad)\b/i.test(narrative);
  const looksEnglish=/\b(the|investigation|found|results|tools|hypotheses|require|causality)\b/i.test(narrative);
  return (lang()==="en"&&looksSpanish)||(lang()==="es"&&looksEnglish)||!narrative?t("investigationSummary"):narrative;
};

async function ensureSession(force=false) {
  if (sessionId && !force) return sessionId;
  const session=await json("/api/chat/sessions",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({language:lang()})});
  sessionId=session._id; localStorage.setItem("mip-chat-session",sessionId); return sessionId;
}

function switchView(view) {
  activeView=view;
  document.querySelectorAll("[data-view]").forEach(x=>{const selected=x.dataset.view===view;x.classList.toggle("active",selected);x.setAttribute("aria-hidden",String(!selected));});
  document.querySelectorAll(".nav-item").forEach(x=>{const selected=x.dataset.viewTarget===view;x.classList.toggle("active",selected);if(selected)x.setAttribute("aria-current","page");else x.removeAttribute("aria-current");});
  closeDetail();
  if(view==="ask") setTimeout(()=>$("question").focus(),0);
}

function renderSuggestions() {
  const text=copy[lang()]; $("hero-title").textContent=text.title; $("hero-copy").textContent=text.body;
  $("question").placeholder=text.placeholder; $("question").setAttribute("aria-label",text.title);
  $("suggestions").innerHTML=text.suggestions.map(q=>`<button type="button" data-question="${esc(q)}">${esc(q)}</button>`).join("");
  document.querySelectorAll("[data-question]").forEach(button=>button.onclick=()=>ask(button.dataset.question).catch(showError));
  applyTranslations();
  setComposerBusy(isAsking);
}

function closeLanguageMenu() {
  $("language-menu").classList.add("hidden");
  $("language-trigger").setAttribute("aria-expanded","false");
}
async function selectLanguage(language) {
  $("language").value=language;
  $("language-code").textContent=language.toUpperCase();
  $("language-label").textContent=language==="es"?"Español":"English";
  document.querySelectorAll("[data-language]").forEach(x=>x.setAttribute("aria-checked",String(x.dataset.language===language)));
  closeLanguageMenu();
  document.documentElement.lang=language;
  renderSuggestions();
  await ensureSession(true);
  await loadDashboard();
  if(detailStack.length){const current=detailStack.pop();if(current.type==="finding")openFinding(current.id);if(current.type==="report")openReport(current.id);if(current.type==="incident")openIncident(current.id);}
}

function filtersText() {
  const parts=[]; if($("start-filter").value)parts.push(`from ${$("start-filter").value}`); if($("end-filter").value)parts.push(`to ${$("end-filter").value}`);
  if($("shift-filter").value)parts.push(`shift ${$("shift-filter").value}`); if($("line-filter").value)parts.push(`line ${$("line-filter").value}`); if($("station-filter").value)parts.push(`station ${$("station-filter").value}`);
  return parts.length?` (${parts.join(", ")})`:"";
}
function filtersActive(){return ["start-filter","end-filter","shift-filter","line-filter","station-filter"].some(id=>$(id).value);}
function updateFilterIndicator(){$("filter-active-dot").classList.toggle("hidden",!filtersActive());}
function closeFilterPanel(){$("ask-filter-panel").classList.add("hidden");$("filter-trigger").setAttribute("aria-expanded","false");}
function showProgress(history=[]) { const labels=["queued","interpreting","validating","executing_tools","explaining","completed"], reached=new Set(history.map(x=>x.status)); $("progress").classList.remove("hidden"); $("progress").innerHTML=labels.map(x=>`<span class="${reached.has(x)?"done":""}">${esc(x.replace("_"," "))}</span>`).join(""); }
function isNearPageBottom() {
  const root=document.documentElement;
  return window.scrollY+window.innerHeight>=root.scrollHeight-180;
}
function scrollConversation(force=false) {
  if(!force&&!isNearPageBottom())return;
  requestAnimationFrame(()=>window.scrollTo({top:document.documentElement.scrollHeight,behavior:"smooth"}));
}
function setComposerBusy(busy) {
  isAsking=busy;
  $("question").disabled=busy;
  $("question-form").querySelector("button").disabled=busy;
  document.querySelectorAll("[data-question]").forEach(button=>button.disabled=busy);
  $("question-form").classList.toggle("busy",busy);
}
function resizeQuestion() {
  const input=$("question");
  input.style.height="auto";
  input.style.height=`${Math.min(input.scrollHeight,150)}px`;
}
function showTyping(stage="interpreting") {
  const labels={
    queued:"Preparing your question…", interpreting:"Understanding your question…", validating:"Checking the analysis plan…",
    executing_tools:"Analyzing production data…", explaining:"Preparing the answer…"
  };
  let typing=$("chat-typing");
  if(!typing){
    $("conversation").insertAdjacentHTML("beforeend",`<article id="chat-typing" class="message assistant typing-message" aria-live="polite"><span class="typing-dots"><i></i><i></i><i></i></span><span class="typing-label"></span></article>`);
    typing=$("chat-typing");
  }
  typing.querySelector(".typing-label").textContent=labels[stage]||labels.interpreting;
}
function removeTyping() { $("chat-typing")?.remove(); }
function table(answer) { if(!answer.rows?.length)return""; return `<div class="table-wrap"><table><thead><tr>${answer.columns.map(x=>`<th>${esc(x)}</th>`).join("")}</tr></thead><tbody>${answer.rows.map(row=>`<tr>${answer.columns.map(key=>`<td>${esc(typeof row[key]==="object"?JSON.stringify(row[key]):row[key])}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`; }
function chartLabel(value) { return value&&typeof value==="object"?Object.values(value).map(chartLabel).join(" · "):String(value??""); }
function chart(answer) { if(!answer.chart?.data?.length)return""; const {data,labelKey,valueKey,valueSuffix=""}=answer.chart, nums=data.map(x=>Number(x[valueKey])).filter(Number.isFinite), max=Math.max(...nums,1); return `<div class="chart">${data.map(row=>{const n=Number(row[valueKey]);return Number.isFinite(n)?`<div class="bar-row"><span>${esc(chartLabel(row[labelKey]))}</span><i style="width:${Math.max(3,n/max*100)}%"></i><b>${esc(`${n}${valueSuffix}`)}</b></div>`:"";}).join("")}</div>`; }
function metricCards(metrics=[]) { return `<div class="metrics">${metrics.map(x=>`<div class="metric-card"><small>${esc(x.label)}</small><strong>${esc(valueText(x))}</strong></div>`).join("")}</div>`; }
function technicalDetails(data) { return `<details><summary>${t("technical")}</summary><pre>${esc(JSON.stringify(data,null,2))}</pre></details>`; }
function actionPlanProposal(proposal,context={}) {
  if(!proposal)return"";
  const baseline=proposal.baseline||{}, target=proposal.target||{};
  const display=metricPresentation(baseline.metric,baseline.value);
  return `<section class="action-plan-proposal"><span class="eyebrow">${t("planProposal")}</span><h3>${esc(proposal.objective)}</h3><dl><dt>${t("ownerRole")}</dt><dd>${esc(roleLabel(proposal.ownerRole))}</dd><dt>${t("baseline")}</dt><dd>${esc(display.label)}: ${esc(valueText(display))}</dd><dt>${t("target")}</dt><dd>${esc(directionLabel(target.direction))} ${esc(Math.round((target.relativeImprovement||0)*100))}%</dd></dl><ol>${(proposal.steps||[]).map(x=>`<li>${esc(x.text)}</li>`).join("")}</ol><div class="actions"><button data-action="create-plan" data-fingerprint="${esc(proposal.findingFingerprint)}" data-investigation="${esc(context.investigationId||"")}" data-report="${esc(context.reportId||"")}">${t("createActionPlan")}</button></div></section>`;
}
function actionPlanCard(plan){const progress={open:20,in_progress:50,validation_pending:75,completed:100,dismissed:100}[plan.status]||0;return `<button class="item interactive-card" data-action-plan="${esc(plan._id)}"><div class="plan-status-row"><span class="badge ${plan.status==="completed"?"verified":""}">${esc(stateLabel(plan.status))}</span><strong>${esc(roleLabel(plan.ownerRole))}</strong></div><h3>${esc(plan.objective)}</h3><p>${esc(plan.problem)}</p><div class="plan-progress"><i style="width:${progress}%"></i></div><small>${t("details")} →</small></button>`;}
async function createActionPlan(fingerprint,investigationId="",reportId=""){if(!confirm(t("confirmPlan")))return;const plan=await json("/api/action-plans",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({finding_fingerprint:fingerprint,confirmed:true,investigation_id:investigationId||null,report_id:reportId||null})});await loadDashboard();await openActionPlan(plan._id);}
async function setActionPlanStatus(id,status){if(status==="completed"&&!confirm(t("confirmComplete")))return;await json(`/api/action-plans/${id}/status`,{method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify({status})});await loadDashboard();await openActionPlan(id);}
async function validateActionPlan(id){await json(`/api/action-plans/${id}/validate`,{method:"POST"});await loadDashboard();await openActionPlan(id);}
async function openActionPlan(id){const data=await json(`/api/action-plans/${id}`),plan=data.plan,latest=(plan.validations||[]).at(-1),baselineMetric=plan.baseline?.metric,baselineDisplay=metricPresentation(baselineMetric,plan.baseline?.value),buttons=plan.status==="open"?`<button data-plan-status="in_progress">${t("startPlan")}</button><button class="secondary" data-plan-status="dismissed">${t("dismissPlan")}</button>`:plan.status==="in_progress"?`<button data-plan-validate>${t("validatePlan")}</button><button class="secondary" data-plan-status="dismissed">${t("dismissPlan")}</button>`:plan.status==="validation_pending"?`<button data-plan-validate>${t("validatePlan")}</button><button data-plan-status="completed">${t("completePlan")}</button><button class="secondary" data-plan-status="in_progress">${t("startPlan")}</button>`:"";const validation=latest?`<div class="validation-result"><strong>${t("lastValidation")}: ${esc(stateLabel(latest.outcome))}</strong><p>${esc(validationValues(baselineMetric,latest.baselineValue,latest.currentValue))} · ${esc(dateText(latest.at))}</p></div>`:"";const html=`<div class="detail-badges"><span class="badge ${plan.status==="completed"?"verified":""}">${esc(stateLabel(plan.status))}</span><span class="badge">${esc(roleLabel(plan.ownerRole))}</span></div><p class="lead">${esc(plan.problem)}</p><section class="detail-section"><h3>${t("objective")}</h3><p>${esc(plan.objective)}</p><ol>${(plan.steps||[]).map(x=>`<li>${esc(x.text)}</li>`).join("")}</ol></section>${metricCards([baselineDisplay,{label:t("target"),value:`${directionLabel(plan.target?.direction)} ${Math.round((plan.target?.relativeImprovement||0)*100)}%`},{label:presentationTerms[lang()].validations,value:(plan.validations||[]).length}])}${validation}<div class="actions">${buttons}</div>${technicalDetails(data)}`;openDetail(t("actionPlans").toUpperCase(),plan.objective,html,{type:"action-plan",id,key:`action-plan:${id}`});document.querySelector("[data-plan-validate]")?.addEventListener("click",()=>validateActionPlan(id).catch(showError));document.querySelectorAll("[data-plan-status]").forEach(x=>x.onclick=()=>setActionPlanStatus(id,x.dataset.planStatus).catch(showError));}
function shortContext(value,max=80){const text=String(value||"").replace(/\s+/g," ").trim();return text.length>max?`${text.slice(0,max-1)}…`:text;}
function mongoId(value){return value?.$oid||value||"unknown";}
function askContextual(question){closeDetail();return ask(question);}
function findingQuestion(data){
  const p=data.presentation||{}, finding=data.finding||{}, location=p.location||{}, subject=finding.subject||{};
  const context=[p.title,location.step,location.station?.name||location.station?.id,location.line?.name||location.line?.id,location.shift?`${t("shift")} ${location.shift}`:null].filter(Boolean).map(x=>shortContext(x)).join("; ");
  return lang()==="es"?`Explica específicamente el hallazgo ${finding.fingerprint}. Contexto: ${context}. ¿Qué evidencia lo sustenta y qué debería validarse?`:`Explain finding ${finding.fingerprint} specifically. Context: ${context}. What evidence supports it and what should be validated?`;
}
function reportQuestion(data){
  const p=data.presentation||{}, report=data.report||{}, period=p.period||report.period||{};
  return lang()==="es"?`Resume específicamente el informe ${report._id} (${p.reportType?.label||report.reportType}) del periodo ${dateText(period.start)} a ${dateText(period.end)}. Destaca hallazgos, investigaciones y recomendaciones principales.`:`Summarize report ${report._id} (${p.reportType?.label||report.reportType}) for ${dateText(period.start)} to ${dateText(period.end)} specifically. Highlight its main findings, investigations, and recommendations.`;
}
function workforceQuestion(row){
  const operator=row.operatorId||t("multipleOperators"), station=mongoId(row.stationId), step=shortContext(row.stepName||t("productionContext")), shift=row.shiftNumber||"unknown", classification=row.classification||"context";
  return lang()==="es"?`Analiza específicamente el contexto laboral de ${operator} en la estación ${station}, turno ${shift}, operación "${step}", clasificado como ${classification}. ¿Es un problema de estación, de turno o una señal individual, y qué evidencia la sustenta?`:`Analyze the workforce context for ${operator} at station ${station}, shift ${shift}, operation "${step}", classified as ${classification}. Is the signal operator-specific, station-wide, or shift-wide, and what evidence supports it?`;
}
const findingTitles={
  en:{loss_concentration:"Concentrated production losses",low_shift_fulfillment:"Low shift performance",step_failure_concentration:"Concentrated step failures",high_rework_signal:"High repeated-work signal",cycle_time_long_tail:"Unstable cycle time",possible_operator_support_opportunity:"Possible support opportunity",station_context_issue:"Station-wide workforce context",shift_context_issue:"Shift-wide workforce context",intervention_improvement:"Improvement after support intervention",intervention_needs_follow_up:"Support intervention needs follow-up"},
  es:{loss_concentration:"Pérdidas de producción concentradas",low_shift_fulfillment:"Bajo rendimiento del turno",step_failure_concentration:"Fallos concentrados en una operación",high_rework_signal:"Señal elevada de trabajo repetido",cycle_time_long_tail:"Tiempo de ciclo inestable",possible_operator_support_opportunity:"Posible oportunidad de apoyo",station_context_issue:"Contexto general de estación",shift_context_issue:"Contexto general de turno",intervention_improvement:"Mejora tras intervención de apoyo",intervention_needs_follow_up:"Intervención de apoyo pendiente de seguimiento"}
};

function answerCard(run) {
  const followAnswer=isNearPageBottom();
  const answer=run.answer, text=copy[answer.language];
  const metrics=(answer.metrics||[]).map(x=>`<div class="metric-card"><small>${esc(x.label)}</small><strong>${esc(x.value)}</strong></div>`).join("");
  const limits=(answer.limitations||[]).length?`<div class="notice"><strong>${text.limitations}</strong><ul>${answer.limitations.map(x=>`<li>${esc(x)}</li>`).join("")}</ul></div>`:"";
  const actions=(answer.actions||[]).map(x=>x.type==="investigate"?`<button class="investigate secondary" data-fingerprint="${esc(x.value)}">${esc(x.label)}</button>`:x.type==="create_action_plan"?`<button class="create-chat-plan secondary" data-fingerprint="${esc(x.value)}">${esc(x.label)}</button>`:`<button class="follow-up secondary" data-question="${esc(x.value)}">${esc(x.label)}</button>`).join("");
  $("conversation").insertAdjacentHTML("beforeend",`<article class="message assistant"><span class="eyebrow">${esc(run.plan.intent)}</span><h2>${esc(answer.headline)}</h2><p>${esc(answer.summary)}</p><div class="metrics">${metrics}</div>${chart(answer)}${table(answer)}${limits}<div class="actions">${actions}</div>${technicalDetails(answer.evidence||[])}</article>`);
  $("conversation").lastElementChild.querySelector(".investigate")?.addEventListener("click",event=>investigateFinding(event.currentTarget.dataset.fingerprint));
  $("conversation").lastElementChild.querySelector(".create-chat-plan")?.addEventListener("click",event=>createActionPlan(event.currentTarget.dataset.fingerprint).catch(showError));
  $("conversation").lastElementChild.querySelector(".follow-up")?.addEventListener("click",event=>ask(event.currentTarget.dataset.question));
  scrollConversation(followAnswer);
}

async function ask(question) {
  const cleanQuestion=String(question||"").trim();
  if(!cleanQuestion||isAsking)return;
  switchView("ask"); setComposerBusy(true); $("question").value=""; resizeQuestion();
  const fullQuestion=cleanQuestion+filtersText();
  $("conversation").insertAdjacentHTML("beforeend",`<article class="message user">${esc(fullQuestion)}</article>`);
  const userMessage=$("conversation").lastElementChild;
  showTyping("queued"); showProgress([{status:"queued"}]);
  requestAnimationFrame(()=>userMessage?.scrollIntoView({behavior:"smooth",block:"center"}));
  try{
    await ensureSession();
    const queued=await json(`/api/chat/sessions/${sessionId}/messages`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({question:fullQuestion,language:lang()})});
    activeRunId=queued.runId;
    while(true){
      const run=await json(`/api/chat/runs/${activeRunId}`);
      const currentStage=run.stageHistory?.at(-1)?.status||run.status;
      showProgress(run.stageHistory); showTyping(currentStage);
      if(run.status==="completed"){removeTyping();answerCard(run);break;}
      if(run.status==="failed")throw new Error(run.error||"Chat run failed");
      await new Promise(resolve=>setTimeout(resolve,700));
    }
  } finally {
    removeTyping(); setComposerBusy(false); $("progress").classList.add("hidden"); $("question").focus();
  }
}

function openDetail(kicker,title,html,entry) {
  if(!$("detail-panel").classList.contains("open"))detailTrigger=document.activeElement;
  $("detail-kicker").textContent=kicker; $("detail-title").textContent=title; $("detail-content").innerHTML=html;
  $("detail-panel").classList.add("open"); $("detail-panel").setAttribute("aria-hidden","false"); $("detail-backdrop").classList.remove("hidden");
  if(entry && detailStack.at(-1)?.key!==entry.key) detailStack.push(entry);
  $("detail-breadcrumbs").innerHTML=detailStack.length>1?`<button id="detail-back" class="link-button">← ${t("back")}</button>`:"";
  $("detail-back")?.addEventListener("click",()=>{detailStack.pop(); const previous=detailStack.pop(); if(previous?.type==="finding")openFinding(previous.id); if(previous?.type==="report")openReport(previous.id); if(previous?.type==="investigation")openInvestigation(previous.id); if(previous?.type==="action-plan")openActionPlan(previous.id); if(previous?.type==="incident")openIncident(previous.id);});
  bindDetailActions();
  $("detail-close").focus();
}
function closeDetail(){ const wasOpen=$("detail-panel").classList.contains("open");$("detail-panel").classList.remove("open");$("detail-panel").setAttribute("aria-hidden","true");$("detail-backdrop").classList.add("hidden");detailStack=[];if(wasOpen&&detailTrigger instanceof HTMLElement)detailTrigger.focus(); }

function locationBlock(p) {
  const location=p.location||{}; return `<section class="detail-section"><h3>${t("location")}</h3><dl><dt>${t("line")}</dt><dd>${esc(location.line?.name||location.line?.id||"—")}</dd><dt>${t("station")}</dt><dd>${esc(location.station?.name||location.station?.id||"—")}</dd><dt>${t("step")}</dt><dd>${esc(location.step||"—")}</dd><dt>${t("shift")}</dt><dd>${esc(location.shift||"—")}</dd><dt>${t("start")}</dt><dd>${esc(dateText(p.period?.start))}</dd><dt>${t("end")}</dt><dd>${esc(dateText(p.period?.end))}</dd></dl></section>`;
}

async function openFinding(fingerprint) {
  const data=await json(`/api/findings/${fingerprint}?language=${lang()}`), p=data.presentation, finding=data.finding;
  const investigations=(data.investigations||[]).map(x=>`<button class="related-card" data-investigation="${esc(x._id)}"><strong>${esc(x.status)}</strong><small>${esc(dateText(x.completedAt||x.createdAt))}</small></button>`).join("")||"<p>—</p>";
  const plans=(data.actionPlans||[]).map(actionPlanCard).join("");
  const html=`<div class="detail-badges"><span class="badge ${esc(p.severity.code)}">${esc(p.severity.label)}</span><span class="badge">${esc(p.status.label)}</span><span class="score">${p.priority.score}/${p.priority.maximum}</span></div><p class="lead">${esc(p.explanation)}</p><div class="priority-explain"><strong>${esc(p.priority.label)}: ${p.priority.score}/${p.priority.maximum}</strong><p>${esc(p.priority.explanation)}</p></div>${metricCards(p.metrics)}${locationBlock(p)}<section class="detail-section"><h3>${t("history")}</h3><dl><dt>${t("first")}</dt><dd>${esc(dateText(p.history.firstDetected))}</dd><dt>${t("last")}</dt><dd>${esc(dateText(p.history.lastDetected))}</dd><dt>${t("timesDetected")}</dt><dd>${esc(p.history.timesDetected)}</dd></dl></section><section class="detail-section"><h3>${t("investigations")}</h3><div class="related-list">${investigations}</div></section>${plans?`<section class="detail-section"><h3>${t("actionPlans")}</h3><div class="related-list">${plans}</div></section>`:actionPlanProposal(data.actionPlanProposal)}${p.limitations.length?`<div class="notice"><strong>${t("limitations")}</strong><ul>${p.limitations.map(x=>`<li>${esc(x)}</li>`).join("")}</ul></div>`:""}<div class="actions"><button data-action="investigate" data-fingerprint="${esc(fingerprint)}">${t("investigate")}</button><button class="secondary" data-action="ask-finding" data-fingerprint="${esc(fingerprint)}">${t("askFinding")}</button></div>${technicalDetails(data)}`;
  openDetail(lang()==="es"?"HALLAZGO ABIERTO":"OPEN FINDING",p.title,html,{type:"finding",id:fingerprint,key:`finding:${fingerprint}`});
  document.querySelector("[data-action='ask-finding']")?.addEventListener("click",()=>askContextual(findingQuestion(data)).catch(showError));
}

async function openReport(reportId) {
  const data=await json(`/api/reports/${reportId}?language=${lang()}`), p=data.presentation, report=data.report;
  const findings=(report.findings||[]).slice(0,10).map(x=>`<button class="related-card" data-finding="${esc(x.fingerprint)}"><span class="badge ${esc(x.severity)}">${esc(x.severity)}</span><strong>${esc(x.summary)}</strong><small>${Math.round(x.priority*100)}/100</small></button>`).join("");
  const recommendations=(report.recommendations||[]).slice(0,10).map(x=>`<div class="recommendation"><strong>${esc(x.action)}</strong><p>${esc(x.rationale)}</p></div>`).join("");
  const plans=(data.actionPlans||[]).map(actionPlanCard).join("");
  const html=`<div class="detail-badges"><span class="badge">${esc(p.reportType.label)}</span><span class="badge ${p.integrity.verified?"verified":""}">${esc(p.integrity.label)}</span></div><p class="lead">${esc(dateText(p.period.start))} → ${esc(dateText(p.period.end))}</p>${metricCards(p.metrics)}<section class="detail-section"><h3>${t("integrity")}</h3><p>${esc(p.integrity.label)}</p></section><section class="detail-section"><h3>Findings</h3><p class="muted">Showing ${Math.min(10,(report.findings||[]).length)} of ${(report.findings||[]).length}</p><div class="related-list">${findings}</div></section><section class="detail-section"><h3>${t("recommendations")}</h3><p class="muted">Showing ${Math.min(10,(report.recommendations||[]).length)} of ${(report.recommendations||[]).length}</p>${recommendations}</section>${plans?`<section class="detail-section"><h3>${t("actionPlans")}</h3><div class="related-list">${plans}</div></section>`:""}${p.limitations.length?`<div class="notice"><strong>${t("limitations")}</strong><ul>${p.limitations.map(x=>`<li>${esc(x)}</li>`).join("")}</ul></div>`:""}<div class="actions"><button data-action="verify-report" data-report="${esc(reportId)}">${t("verify")}</button><button class="secondary" data-action="ask-report" data-report="${esc(reportId)}">${t("askReport")}</button></div>${technicalDetails(data)}`;
  openDetail("AUDITABLE REPORT",p.title,html,{type:"report",id:reportId,key:`report:${reportId}`});
  document.querySelector("[data-action='ask-report']")?.addEventListener("click",()=>askContextual(reportQuestion(data)).catch(showError));
}

async function openInvestigation(id) {
  const data=await json(`/api/investigations/${id}`), x=data.investigation;
  const hypotheses=(x.hypotheses||[]).map(h=>`<div class="recommendation"><strong>${esc(h.statement)}</strong><p>${esc(h.requiredCheck)}</p></div>`).join("")||"<p>—</p>";
  const plans=(data.actionPlans||[]).map(actionPlanCard).join("");
  const html=`<div class="detail-badges"><span class="badge">${esc(stateLabel(x.status))}</span><span class="badge">${esc(readableWords(x.mode))}</span></div><p class="lead">${esc(investigationNarrative(x.narrative))}</p><section class="detail-section"><h3>${t("hypotheses")}</h3>${hypotheses}</section><section class="detail-section"><h3>${lang()==="es"?"Resumen de evidencia":"Evidence summary"}</h3>${metricCards([{label:t("facts"),value:(x.facts||[]).length},{label:t("toolRuns"),value:(x.toolRuns||[]).length},{label:t("hypotheses"),value:(x.hypotheses||[]).length}])}</section>${plans?`<section class="detail-section"><h3>${t("actionPlans")}</h3><div class="related-list">${plans}</div></section>`:actionPlanProposal(data.actionPlanProposal,{investigationId:id})}<div class="actions"><button class="secondary" data-finding="${esc(x.findingFingerprint)}">${t("openSourceFinding")}</button></div>${technicalDetails(data)}`;
  openDetail("INVESTIGATION","Investigation detail",html,{type:"investigation",id,key:`investigation:${id}`});
}

async function investigateFinding(fingerprint) {
  if(!confirm(t("investigating")))return;
  const result=await json(`/api/findings/${fingerprint}/investigate?use_llm=false`,{method:"POST"});
  await openInvestigation(result.investigation_id||result.investigationId);
}

function incidentCard(x){const count=(x.findingFingerprints||[]).length,kind=x.kind==="correlated"?t("correlatedIncident"):t("singleSignalIncident");return `<button class="item interactive-card incident-card" data-incident="${esc(x._id)}"><div class="item-top"><span class="badge ${esc(x.severity)}">${esc(readableWords(x.severity))}</span><strong>${Math.round(x.priority*100)}/100</strong></div><div class="incident-kind"><span>${esc(kind)}</span><b>${count} ${t("incidentSignals")}</b></div><h3>${esc(x.title)}</h3><p>${esc(x.summary)}</p><div class="incident-context">${Object.entries(x.context||{}).filter(([,v])=>v!==null&&v!=="").slice(0,3).map(([k,v])=>`<span>${esc(readableWords(k))}: ${esc(v)}</span>`).join("")}</div><small>${t("details")} →</small></button>`;}
async function createIncidentPlan(id){if(!confirm(t("confirmIncidentPlan")))return;await json(`/api/incidents/${id}/action-plan`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({confirmed:true})});await loadDashboard();await openIncident(id);}
async function investigateIncident(id){await json(`/api/incidents/${id}/investigate`,{method:"POST"});await loadDashboard();await openIncident(id);}
async function validateIncident(id){await json(`/api/incidents/${id}/validate`,{method:"POST"});await loadDashboard();await openIncident(id);}
async function resolveIncident(id){if(!confirm(t("confirmResolveIncident")))return;await json(`/api/incidents/${id}/status`,{method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify({status:"resolved",confirmed:true})});await loadDashboard();await openIncident(id);}
function incidentRelationCard(r){const context=[r.context?.operation,r.context?.shiftNumber?`${t("shift")} ${r.context.shiftNumber}`:null,r.context?.stationId].filter(Boolean).join(" · ");return `<button class="related-card weak-relation" data-incident="${esc(r.incidentId)}"><span class="badge ${esc(r.severity)}">${esc(readableWords(r.severity))}</span><strong>${esc(r.title||r.incidentId)}</strong><span class="relation-context">${esc(context||(r.findingTypes||[]).map(readableWords).join(", ")||"")}</span><small>${t("relationReason")}: ${esc(readableWords(r.reason))} · ${Math.round(r.confidence*100)}% · ${t("unconfirmed")}</small></button>`;}
async function openIncident(id){
  const data=await json(`/api/incidents/${id}`),x=data.incident;
  const findings=(data.findings||[]).map(f=>`<button class="related-card" data-finding="${esc(f.fingerprint)}"><span class="badge ${esc(f.severity)}">${esc(findingTitles[lang()][f.finding_type]||readableWords(f.finding_type))}</span><strong>${esc(f.summary)}</strong><small>${Math.round(f.priority*100)}/100</small></button>`).join("");
  const relations=(x.suggestedRelations||[]).map(r=>`<button class="related-card weak-relation" data-incident="${esc(r.incidentId)}"><strong>${esc(readableWords(r.reason))}</strong><small>${Math.round(r.confidence*100)}% · ${esc(t("unconfirmed"))}</small></button>`).join("")||"<p>—</p>";
  const investigations=(data.investigations||[]).map(i=>`<div class="recommendation"><strong>${esc(stateLabel(i.status))}</strong><p>${esc(i.limitations?.join(" · "))}</p></div>`).join("")||"<p>—</p>";
  const plan=data.actionPlan,proposal=data.actionPlanProposal,baselines=(plan?.baselines||proposal?.baselines||[]),baselineCards=metricCards(baselines.map(b=>metricPresentation(b.metric,b.value)));
  const planBlock=plan?`<section class="action-plan-proposal"><span class="eyebrow">${t("planProposal")}</span><h3>${esc(plan.objective)}</h3>${baselineCards}<div class="actions"><button data-incident-validate>${t("validateIncident")}</button>${plan.validations?.length?`<button data-incident-resolve>${t("resolveIncident")}</button>`:""}</div></section>`:proposal?`<section class="action-plan-proposal"><span class="eyebrow">${t("planProposal")}</span><h3>${esc(proposal.objective)}</h3>${baselineCards}<ol>${(proposal.steps||[]).map(s=>`<li>${esc(s.text)}</li>`).join("")}</ol><button data-incident-plan>${t("createIncidentPlan")}</button></section>`:"";
  const correlationNote=lang()==="es"?"La correlación no demuestra una causa común.":"Correlation does not prove a common cause.";
  const html=`<div class="detail-badges"><span class="badge ${esc(x.severity)}">${esc(stateLabel(x.status))}</span><span class="badge">${esc(stateLabel(x.kind))}</span><span class="score">${Math.round(x.priority*100)}/100</span></div><p class="lead">${esc(x.summary)}</p><div class="priority-explain"><strong>${t("groupingReason")}</strong><p>${esc(readableWords(x.correlationReason))} · ${Math.round(x.correlationConfidence*100)}% ${esc(presentationTerms[lang()].confidence)}. ${esc(correlationNote)}</p></div>${metricCards([{label:t("incidentSignals"),value:(x.findingFingerprints||[]).length},{label:presentationTerms[lang()].signalTypes,value:(x.findingTypes||[]).length},{label:presentationTerms[lang()].historyEvents,value:(x.history||[]).length}])}<section class="detail-section"><h3>${t("individualEvidence")}</h3><div class="related-list">${findings}</div></section><section class="detail-section"><h3>${t("suggestedRelations")}</h3><div class="related-list">${relations}</div></section><section class="detail-section"><h3>${t("investigations")}</h3>${investigations}</section>${planBlock}<div class="actions"><button data-incident-investigate>${t("investigateIncident")}</button></div>${technicalDetails(data)}`;
  openDetail(t("incidents").toUpperCase(),x.title,html,{type:"incident",id,key:`incident:${id}`});
  document.querySelector("[data-incident-investigate]")?.addEventListener("click",()=>investigateIncident(id).catch(showError));document.querySelector("[data-incident-plan]")?.addEventListener("click",()=>createIncidentPlan(id).catch(showError));document.querySelector("[data-incident-validate]")?.addEventListener("click",()=>validateIncident(id).catch(showError));document.querySelector("[data-incident-resolve]")?.addEventListener("click",()=>resolveIncident(id).catch(showError));bindDetailActions();
}

function bindDetailActions() {
  document.querySelectorAll("[data-incident]").forEach(x=>x.onclick=()=>openIncident(x.dataset.incident).catch(showError));
  document.querySelectorAll("[data-finding]").forEach(x=>x.onclick=()=>openFinding(x.dataset.finding).catch(showError));
  document.querySelectorAll("[data-investigation]").forEach(x=>x.onclick=()=>openInvestigation(x.dataset.investigation).catch(showError));
  document.querySelectorAll("[data-action-plan]").forEach(x=>x.onclick=()=>openActionPlan(x.dataset.actionPlan).catch(showError));
  document.querySelector("[data-action='create-plan']")?.addEventListener("click",e=>createActionPlan(e.currentTarget.dataset.fingerprint,e.currentTarget.dataset.investigation,e.currentTarget.dataset.report).catch(showError));
  document.querySelector("[data-action='investigate']")?.addEventListener("click",e=>investigateFinding(e.currentTarget.dataset.fingerprint).catch(showError));
  document.querySelector("[data-action='verify-report']")?.addEventListener("click",async e=>{const result=await json(`/api/reports/${e.currentTarget.dataset.report}/verify`); alert(`${t("integrity")}: ${result.ok?t("verified"):"FAILED"}`);});
}

function findingCard(x){const p=x.presentation?.language===lang()?x.presentation:{},title=p.title||findingTitles[lang()][x.finding_type]||x.title,explanation=p.explanation||(lang()==="es"?"Señal operativa verificada que requiere revisión y validación del contexto.":x.summary);return `<button class="item interactive-card" data-finding="${esc(x.fingerprint)}"><div class="item-top"><span class="badge ${esc(x.severity)}">${esc(p.severity?.label||x.severity)}</span><strong>${Math.round(x.priority*100)}/100</strong></div><h3>${esc(title)}</h3><p>${esc(explanation)}</p><small>${t("details")} →</small></button>`;}
function reportCard(x){return `<button class="item interactive-card" data-report="${esc(x._id)}"><span class="badge">${esc(readableWords(x.reportType))}</span><h3>${esc(readableWords(x.reportVersion))}</h3><p>${esc(x.summary?.openFindingsIncluded||0)} ${t("findings")} · ${esc(x.summary?.recommendations||0)} ${t("recommendationCount")}</p><small>${t("details")} →</small></button>`;}
function workforceSignalCard(x){const label=readableWords(x.classification||"operator_specific"),retry=Math.round((x.retryRate||0)*100),failure=Math.round((x.failureRate||0)*100),operatorLabel=lang()==="es"?"Operador seudónimo":"Pseudonymous operator";return `<button class="item interactive-card workforce-card" data-workforce-signal><div class="workforce-card-top"><span class="badge">${esc(label)}</span><span class="evidence-pill">${esc(x.samples||0)} ${t("samples")}</span></div><h3>${esc(x.stepName||t("productionContext"))}</h3><div class="workforce-operator"><span>${operatorLabel}</span><strong>${esc(x.operatorId||t("multipleOperators"))}</strong></div><div class="workforce-card-metrics"><span><small>${t("retryRate")}</small><strong>${retry}%</strong></span><span><small>${t("failureRate")}</small><strong>${failure}%</strong></span><span><small>${t("comparableOperators")}</small><strong>${esc(x.operatorCount||0)}</strong></span></div><small class="card-link">${t("details")} →</small></button>`;}
function interventionCard(x){const before=Math.round((x.before?.retryRate||0)*100),after=Math.round((x.after?.retryRate||0)*100),operatorLabel=lang()==="es"?"Operador seudónimo":"Pseudonymous operator";return `<button class="item interactive-card workforce-card intervention-card" data-workforce-intervention="${esc(x.interventionId)}"><div class="workforce-card-top"><span class="badge ${x.outcome==="improved"?"verified":""}">${esc(stateLabel(x.outcome))}</span><span class="evidence-pill">${esc((x.before?.samples||0)+(x.after?.samples||0))} ${t("samples")}</span></div><h3>${esc(x.stepName||t("supportIntervention"))}</h3><div class="workforce-operator"><span>${operatorLabel}</span><strong>${esc(x.operatorId)}</strong></div><div class="workforce-card-metrics intervention-metrics"><span><small>${t("beforeRetry")}</small><strong>${before}%</strong></span><span><small>${t("afterRetry")}</small><strong>${after}%</strong></span></div><small class="card-link">${t("details")} →</small></button>`;}
function openWorkforceSignal(row){const html=`<div class="detail-badges"><span class="badge">${esc(readableWords(row.classification||"context"))}</span><span class="badge verified">${row.sufficientEvidence?t("sufficientEvidence"):t("insufficientEvidence")}</span></div><p class="lead">${t("contextWorthReview")}</p>${metricCards([{label:t("samples"),value:row.samples||0},{label:t("comparableOperators"),value:row.operatorCount||0},{label:t("retryRate"),value:Math.round((row.retryRate||0)*100),unit:"percent"},{label:t("failureRate"),value:Math.round((row.failureRate||0)*100),unit:"percent"}])}<div class="notice"><strong>${t("requiredInterpretation")}</strong><p>${t("requiredInterpretationBody")}</p></div><div class="actions"><button data-action="ask-workforce">${t("askAssistant")}</button></div>${technicalDetails(row)}`;openDetail(t("workforceTitle").toUpperCase(),row.stepName||t("contextSignals"),html,{type:"workforce",id:row.operatorId||row.stationId,key:`workforce:${row.operatorId||row.stationId||row.shiftNumber}`});document.querySelector("[data-action='ask-workforce']")?.addEventListener("click",()=>askContextual(workforceQuestion(row)).catch(showError));}
async function openWorkforceIntervention(id){const data=await json(`/api/workforce/interventions/${id}?language=${lang()}`), rows=data.presentationRows||[], row=rows.find(x=>x.interventionId===id)||rows[0]||{};const html=`<div class="detail-badges"><span class="badge verified">${esc(row.outcome?stateLabel(row.outcome):t("interventionFollowup"))}</span></div><p class="lead">${t("beforeAfterLead")}</p>${metricCards([{label:t("beforeSamples"),value:row.before?.samples||0},{label:t("afterSamples"),value:row.after?.samples||0},{label:t("beforeRetry"),value:Math.round((row.before?.retryRate||0)*100),unit:"percent"},{label:t("afterRetry"),value:Math.round((row.after?.retryRate||0)*100),unit:"percent"}])}<div class="notice"><strong>${t("nonCausal")}</strong><p>${t("nonCausalBody")}</p></div>${technicalDetails(data)}`;openDetail(t("interventionFollowup").toUpperCase(),row.stepName||t("supportIntervention"),html,{type:"workforce",id,key:`intervention:${id}`});}
async function loadDashboard(){const params=new URLSearchParams({limit:"30"}),status=$("incident-status")?.value||"",severity=$("incident-severity")?.value||"";if(status)params.set("status",status);if(severity)params.set("severity",severity);if($("line-filter")?.value)params.set("line_id",$("line-filter").value);if($("station-filter")?.value)params.set("station_id",$("station-filter").value);if($("shift-filter")?.value)params.set("shift_number",$("shift-filter").value);const[health,incidents,findings,reports,plans,workforce,signals,interventions]=await Promise.all([json("/api/health"),json(`/api/incidents?${params}`),json("/api/findings?limit=30"),json("/api/reports?limit=4"),json("/api/action-plans?limit=8"),json("/api/workforce/summary"),json(`/api/workforce/signals?limit=12&language=${lang()}`),json(`/api/workforce/interventions?limit=8&language=${lang()}`)]);$("system-status").textContent=`${health.database} · Ollama ${health.ollama.primaryReady?t("ready"):t("fallback")}`;$("system-status").classList.add("online");$("finding-count").textContent=incidents.length;$("incidents").innerHTML=incidents.map(incidentCard).join("")||`<p>${t("noIncidents")}</p>`;$("findings").innerHTML=findings.map(findingCard).join("")||"<p>—</p>";$("report-count").textContent=reports.length;$("reports").innerHTML=reports.map(reportCard).join("")||"<p>—</p>";$("action-plans").innerHTML=plans.map(actionPlanCard).join("")||`<p>${t("noActionPlans")}</p>`;const signalRows=signals.presentationRows||[], interventionRows=interventions.presentationRows||[];$("workforce-count").textContent=signalRows.length;$("workforce-summary").innerHTML=metricCards([{label:t("syntheticProfiles"),value:workforce.profiles||0},{label:t("contextEvents"),value:workforce.events||0},{label:t("openSignals"),value:signalRows.length},{label:t("interventionsLabel"),value:workforce.interventions||0}]);$("workforce-signals").innerHTML=signalRows.map(workforceSignalCard).join("")||`<p>${t("noSignals")}</p>`;$("workforce-interventions").innerHTML=interventionRows.map(interventionCard).join("")||`<p>${t("noInterventions")}</p>`;document.querySelectorAll("[data-incident]").forEach(x=>x.onclick=()=>openIncident(x.dataset.incident).catch(showError));document.querySelectorAll("[data-finding]").forEach(x=>x.onclick=()=>openFinding(x.dataset.finding).catch(showError));document.querySelectorAll("[data-report]").forEach(x=>x.onclick=()=>openReport(x.dataset.report).catch(showError));document.querySelectorAll("[data-action-plan]").forEach(x=>x.onclick=()=>openActionPlan(x.dataset.actionPlan).catch(showError));document.querySelectorAll("[data-workforce-signal]").forEach((x,index)=>x.onclick=()=>openWorkforceSignal(signalRows[index]));document.querySelectorAll("[data-workforce-intervention]").forEach(x=>x.onclick=()=>openWorkforceIntervention(x.dataset.workforceIntervention).catch(showError));}

$("question-form").onsubmit=event=>{event.preventDefault();ask($("question").value).catch(showError);};
$("question").addEventListener("keydown",event=>{if(event.key==="Enter"&&!event.shiftKey){event.preventDefault();$("question-form").requestSubmit();}});
$("question").addEventListener("input",resizeQuestion);
$("language-trigger").onclick=()=>{const open=$("language-menu").classList.contains("hidden");$("language-menu").classList.toggle("hidden",!open);$("language-trigger").setAttribute("aria-expanded",String(open));};
document.querySelectorAll("[data-language]").forEach(x=>x.onclick=()=>{selectLanguage(x.dataset.language).catch(showError);});
$("filter-trigger").onclick=()=>{const open=$("ask-filter-panel").classList.contains("hidden");$("ask-filter-panel").classList.toggle("hidden",!open);$("filter-trigger").setAttribute("aria-expanded",String(open));};
document.querySelectorAll("#ask-filter-panel input").forEach(x=>x.addEventListener("input",updateFilterIndicator));
document.addEventListener("click",event=>{if(!$("language-switcher").contains(event.target))closeLanguageMenu();if(!document.querySelector(".ask-settings").contains(event.target))closeFilterPanel();});
$("clear-filters").onclick=()=>{document.querySelectorAll("#ask-filter-panel input").forEach(x=>x.value="");updateFilterIndicator();};
$("show-incidents").onclick=()=>{$("incidents").classList.remove("hidden");$("findings").classList.add("hidden");$("show-incidents").classList.add("active");$("show-findings").classList.remove("active");};
$("show-findings").onclick=()=>{$("findings").classList.remove("hidden");$("incidents").classList.add("hidden");$("show-findings").classList.add("active");$("show-incidents").classList.remove("active");};
$("incident-status").onchange=()=>loadDashboard().catch(showError);
$("incident-severity").onchange=()=>loadDashboard().catch(showError);
document.querySelectorAll("[data-view-target]").forEach(x=>x.addEventListener("click",()=>switchView(x.dataset.viewTarget)));
$("detail-close").onclick=closeDetail;$("detail-backdrop").onclick=closeDetail;document.addEventListener("keydown",e=>{if(e.key==="Escape"){closeLanguageMenu();closeFilterPanel();closeDetail();}});
switchView("ask");renderSuggestions();updateFilterIndicator();ensureSession().then(loadDashboard).catch(error=>{$("system-status").textContent=error.message;});
function showError(error){const followError=isNearPageBottom();removeTyping();setComposerBusy(false);$("progress").classList.add("hidden");$("conversation").insertAdjacentHTML("beforeend",`<article class="message assistant notice"><strong>${t("unable")}</strong><p>${esc(error.message)}</p></article>`);scrollConversation(followError);}
