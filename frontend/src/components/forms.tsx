import { useState } from 'react'
import { splitList } from '../lib/utils'
import { useForm } from '../pages/auth'
import { Button, Input, Select, Textarea } from './ui'
import { Notice, useAction } from './common'

export function CompanyForm({ company, onSave }: { company?: any; onSave: (value: any) => Promise<unknown> }) {
  const { values, field } = useForm({
    name: company?.name ?? '', industry: company?.industry ?? '', website: company?.website ?? '',
    location: company?.location ?? '', description: company?.description ?? '',
  })
  const { busy, error, message, run } = useAction()
  return (
    <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); run(() => onSave(values), 'Saved.') }}>
      <Notice error={error} message={message} />
      <div className="grid gap-3 sm:grid-cols-2">
        <Input label="Company name" required {...field('name')} />
        <Input label="Industry" {...field('industry')} />
        <Input label="Website" {...field('website')} />
        <Input label="Location" {...field('location')} />
      </div>
      <Textarea label="About the company" {...field('description')} />
      <Button type="submit" loading={busy}>Save company</Button>
    </form>
  )
}

export function JobForm({ job, companies, onSave }: {
  job?: any; companies?: any[]; onSave: (value: any) => Promise<unknown>
}) {
  const { values, field } = useForm({
    company_id: job?.company_id ?? companies?.[0]?.id ?? '', title: job?.title ?? '',
    description: job?.description ?? '', min_readiness: job?.min_readiness ?? 60, min_cgpa: job?.min_cgpa ?? 0,
    max_backlogs: job?.max_backlogs ?? 0, openings: job?.openings ?? 1,
  })
  const [skills, setSkills] = useState<string>(job?.required_skills.join(', ') ?? '')
  const [departments, setDepartments] = useState<string>(job?.eligible_departments.join(', ') ?? '')
  const { busy, error, run } = useAction()
  return (
    <form className="max-h-[70vh] space-y-3 overflow-y-auto pr-1" onSubmit={(e) => {
      e.preventDefault()
      run(() => onSave({ ...values, required_skills: splitList(skills), eligible_departments: splitList(departments) }))
    }}>
      <Notice error={error} />
      {companies && !job && (
        <Select label="Company" required {...field('company_id')}
          options={companies.map((c) => ({ value: c.id, label: c.name }))} />
      )}
      <Input label="Job title" required {...field('title')} />
      <Textarea label="Job description" required rows={5} {...field('description')} />
      <Input label="Required skills, separated by commas" required value={skills} onChange={(e) => setSkills(e.target.value)} />
      <div className="grid grid-cols-2 gap-3">
        <Input label="Minimum readiness score" type="number" min={0} max={100} {...field('min_readiness')} />
        <Input label="Minimum CGPA" type="number" min={0} max={10} step="0.1" {...field('min_cgpa')} />
        <Input label="Maximum backlogs" type="number" min={0} {...field('max_backlogs')} />
        <Input label="Openings" type="number" min={1} {...field('openings')} />
      </div>
      <Input label="Eligible departments (empty = all)" value={departments} onChange={(e) => setDepartments(e.target.value)} />
      <Button type="submit" loading={busy}>Save job</Button>
    </form>
  )
}
