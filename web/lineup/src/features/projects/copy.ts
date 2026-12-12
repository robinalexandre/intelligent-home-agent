/** The words of Projects: plans of dated steps, and the goals shown as measured projects (docs/projects.md). */

import { localized, pluralEn, pluralEs, pluralFr } from '../../shared/i18n';

const NNBSP = ' ';

const fr = {
  title: 'Projets',
  subtitle: `Planifie une longue tâche en étapes datées${NNBSP}: tu valides, chaque étape devient un rappel.`,
  off: 'Les projets sont coupés sur ton hub.',
  new: 'Nouveau projet',
  back: 'Projets',
  plans: 'Plans',
  goals: 'Objectifs mesurés',
  goalsNote: 'Ils se règlent dans Sport et activité.',
  empty: 'Aucun projet pour l’instant.',
  emptyDetail: `Des vacances, un itinéraire, un déménagement${NNBSP}: demande à l’assistant de t’aider à planifier, ou ajoute un plan toi-même.`,
  stepsCount: (n: number) => `${n} ${pluralFr(n, 'étape', 'étapes')}`,
  summary: (drafts: number, validated: number, done: number) => {
    const parts: string[] = [];
    if (drafts > 0) parts.push(`${drafts} ${pluralFr(drafts, 'brouillon', 'brouillons')}`);
    if (validated > 0) parts.push(`${validated} ${pluralFr(validated, 'en rappel', 'en rappel')}`);
    if (done > 0) parts.push(`${done} ${pluralFr(done, 'faite', 'faites')}`);
    return parts.join(' · ');
  },
  next: (day: string) => `Prochaine étape${NNBSP}: ${day}`,
  state: {
    draft: 'Brouillon',
    validated: 'Rappel créé',
    done: 'Faite',
  } as Record<string, string>,
  noReminders: `Ce serveur n’a pas de dépôt de notes${NNBSP}: les étapes ne peuvent pas devenir des rappels.`,
  neverBooks: `L’assistant ne réserve et ne paie jamais${NNBSP}: réserver ou payer reste une étape pour toi.`,
  detail: {
    notes: 'Notes',
    steps: 'Étapes',
    noSteps: 'Aucune étape pour l’instant.',
    validate: (n: number) => `Valider ${n} ${pluralFr(n, 'étape', 'étapes')}`,
    validateHint: 'Chaque étape validée devient un rappel à sa date.',
    done: 'Faite',
    undo: 'Pas encore faite',
    addStep: 'Ajouter une étape',
    removeStep: 'Retirer cette étape',
    delete: 'Supprimer le projet',
    deleteTitle: `Supprimer ce projet${NNBSP}?`,
    deleteMessage: (name: string) => `« ${name} » sera supprimé. Les rappels déjà créés restent.`,
    stepLabel: (title: string, state: string) => `${title}, ${state}`,
    markDone: (title: string) => `Marquer « ${title} » comme faite`,
    pick: (title: string) => `Valider « ${title} »`,
    changed: `Des étapes ont changé depuis que tu les as vues${NNBSP}: rien n’a été créé. Relis-les et valide à nouveau.`,
  },
  form: {
    newTitle: 'Nouveau projet',
    title: 'Titre',
    notes: 'Notes (facultatif)',
    space: 'Espace',
    spaceNone: 'Les deux',
    perso: 'Perso',
    pro: 'Pro',
    steps: 'Étapes',
    stepTitle: 'Étape',
    stepDay: 'Jour',
    add: 'Ajouter une étape',
    create: 'Créer',
    fieldMissing: 'Complète ce champ.',
  },
  toast: {
    created: 'Projet créé',
    validated: 'Étapes validées',
    saved: 'Projet enregistré',
    deleted: 'Projet supprimé',
  },
};

const en: typeof fr = {
  title: 'Projects',
  subtitle: 'Plan a long task in dated steps: you validate, each step becomes a reminder.',
  off: 'Projects are turned off on your hub.',
  new: 'New project',
  back: 'Projects',
  plans: 'Plans',
  goals: 'Measured goals',
  goalsNote: 'They are set in Sport and activity.',
  empty: 'No project yet.',
  emptyDetail: 'Holidays, a route, a move: ask the assistant to help you plan, or add a plan yourself.',
  stepsCount: (n: number) => `${n} ${pluralEn(n, 'step', 'steps')}`,
  summary: (drafts: number, validated: number, done: number) => {
    const parts: string[] = [];
    if (drafts > 0) parts.push(`${drafts} ${pluralEn(drafts, 'draft', 'drafts')}`);
    if (validated > 0) parts.push(`${validated} ${pluralEn(validated, 'reminder', 'reminders')}`);
    if (done > 0) parts.push(`${done} done`);
    return parts.join(' · ');
  },
  next: (day: string) => `Next step: ${day}`,
  state: {
    draft: 'Draft',
    validated: 'Reminder set',
    done: 'Done',
  } as Record<string, string>,
  noReminders: 'This server has no notes repository: steps cannot become reminders.',
  neverBooks: 'The assistant never books or pays: booking or paying stays a step for you.',
  detail: {
    notes: 'Notes',
    steps: 'Steps',
    noSteps: 'No step yet.',
    validate: (n: number) => `Validate ${n} ${pluralEn(n, 'step', 'steps')}`,
    validateHint: 'Each validated step becomes a reminder on its day.',
    done: 'Done',
    undo: 'Not done yet',
    addStep: 'Add a step',
    removeStep: 'Remove this step',
    delete: 'Delete project',
    deleteTitle: 'Delete this project?',
    deleteMessage: (name: string) => `“${name}” will be deleted. Reminders already made stay.`,
    stepLabel: (title: string, state: string) => `${title}, ${state}`,
    markDone: (title: string) => `Mark “${title}” as done`,
    pick: (title: string) => `Validate “${title}”`,
    changed: 'Some steps changed since you saw them: nothing was made. Read them again and validate again.',
  },
  form: {
    newTitle: 'New project',
    title: 'Title',
    notes: 'Notes (optional)',
    space: 'Space',
    spaceNone: 'Both',
    perso: 'Personal',
    pro: 'Pro',
    steps: 'Steps',
    stepTitle: 'Step',
    stepDay: 'Day',
    add: 'Add a step',
    create: 'Create',
    fieldMissing: 'Fill in this field.',
  },
  toast: {
    created: 'Project created',
    validated: 'Steps validated',
    saved: 'Project saved',
    deleted: 'Project deleted',
  },
};

const es: typeof fr = {
  title: 'Proyectos',
  subtitle: 'Planifica una tarea larga en pasos con fecha: tú validas y cada paso es un recordatorio.',
  off: 'Los proyectos están desactivados en tu hub.',
  new: 'Nuevo proyecto',
  back: 'Proyectos',
  plans: 'Planes',
  goals: 'Objetivos medidos',
  goalsNote: 'Se ajustan en Deporte y actividad.',
  empty: 'Aún no hay proyectos.',
  emptyDetail: 'Unas vacaciones, una ruta, una mudanza: pide al asistente que te ayude a planificar, o añade un plan tú mismo.',
  stepsCount: (n: number) => `${n} ${pluralEs(n, 'paso', 'pasos')}`,
  summary: (drafts: number, validated: number, done: number) => {
    const parts: string[] = [];
    if (drafts > 0) parts.push(`${drafts} ${pluralEs(drafts, 'borrador', 'borradores')}`);
    if (validated > 0) parts.push(`${validated} ${pluralEs(validated, 'recordatorio', 'recordatorios')}`);
    if (done > 0) parts.push(`${done} ${pluralEs(done, 'hecho', 'hechos')}`);
    return parts.join(' · ');
  },
  next: (day: string) => `Próximo paso: ${day}`,
  state: {
    draft: 'Borrador',
    validated: 'Recordatorio creado',
    done: 'Hecho',
  } as Record<string, string>,
  noReminders: 'Este servidor no tiene un repositorio de notas: los pasos no pueden ser recordatorios.',
  neverBooks: 'El asistente nunca reserva ni paga: reservar o pagar sigue siendo un paso para ti.',
  detail: {
    notes: 'Notas',
    steps: 'Pasos',
    noSteps: 'Aún no hay pasos.',
    validate: (n: number) => `Validar ${n} ${pluralEs(n, 'paso', 'pasos')}`,
    validateHint: 'Cada paso validado se convierte en un recordatorio en su fecha.',
    done: 'Hecho',
    undo: 'Aún no hecho',
    addStep: 'Añadir un paso',
    removeStep: 'Quitar este paso',
    delete: 'Eliminar el proyecto',
    deleteTitle: '¿Eliminar este proyecto?',
    deleteMessage: (name: string) => `«${name}» se eliminará. Los recordatorios ya creados se quedan.`,
    stepLabel: (title: string, state: string) => `${title}, ${state}`,
    markDone: (title: string) => `Marcar «${title}» como hecho`,
    pick: (title: string) => `Validar «${title}»`,
    changed: 'Algunos pasos cambiaron desde que los viste: no se creó nada. Léelos de nuevo y valida otra vez.',
  },
  form: {
    newTitle: 'Nuevo proyecto',
    title: 'Título',
    notes: 'Notas (opcional)',
    space: 'Espacio',
    spaceNone: 'Ambos',
    perso: 'Personal',
    pro: 'Pro',
    steps: 'Pasos',
    stepTitle: 'Paso',
    stepDay: 'Día',
    add: 'Añadir un paso',
    create: 'Crear',
    fieldMissing: 'Rellena este campo.',
  },
  toast: {
    created: 'Proyecto creado',
    validated: 'Pasos validados',
    saved: 'Proyecto guardado',
    deleted: 'Proyecto eliminado',
  },
};

const zh: typeof fr = {
  title: '项目',
  subtitle: '把长期任务拆成带日期的步骤：你确认后，每一步都会成为提醒。',
  off: '你的 hub 已关闭项目。',
  new: '新项目',
  back: '项目',
  plans: '计划',
  goals: '可衡量的目标',
  goalsNote: '在“运动与活动”中设置。',
  empty: '还没有项目。',
  emptyDetail: '假期、路线、搬家：让助手帮你规划，或自己添加一个计划。',
  stepsCount: (n: number) => `${n} 个步骤`,
  summary: (drafts: number, validated: number, done: number) => {
    const parts: string[] = [];
    if (drafts > 0) parts.push(`${drafts} 个草稿`);
    if (validated > 0) parts.push(`${validated} 个提醒`);
    if (done > 0) parts.push(`${done} 个已完成`);
    return parts.join(' · ');
  },
  next: (day: string) => `下一步：${day}`,
  state: {
    draft: '草稿',
    validated: '已设提醒',
    done: '已完成',
  } as Record<string, string>,
  noReminders: '此服务器没有笔记仓库：步骤无法成为提醒。',
  neverBooks: '助手从不预订或付款：预订或付款始终由你自己完成。',
  detail: {
    notes: '备注',
    steps: '步骤',
    noSteps: '还没有步骤。',
    validate: (n: number) => `确认 ${n} 个步骤`,
    validateHint: '每个确认的步骤会在其日期成为一条提醒。',
    done: '已完成',
    undo: '尚未完成',
    addStep: '添加步骤',
    removeStep: '移除此步骤',
    delete: '删除项目',
    deleteTitle: '删除此项目？',
    deleteMessage: (name: string) => `“${name}”将被删除。已创建的提醒会保留。`,
    stepLabel: (title: string, state: string) => `${title}，${state}`,
    markDone: (title: string) => `将“${title}”标记为已完成`,
    pick: (title: string) => `确认“${title}”`,
    changed: '有些步骤在你查看之后发生了变化：没有创建任何内容。请重新查看后再确认。',
  },
  form: {
    newTitle: '新项目',
    title: '标题',
    notes: '备注（可选）',
    space: '空间',
    spaceNone: '两者',
    perso: '个人',
    pro: '工作',
    steps: '步骤',
    stepTitle: '步骤',
    stepDay: '日期',
    add: '添加步骤',
    create: '创建',
    fieldMissing: '请填写此项。',
  },
  toast: {
    created: '已创建项目',
    validated: '已确认步骤',
    saved: '已保存项目',
    deleted: '已删除项目',
  },
};

export const projectsCopy = localized({ fr, en, es, zh });
