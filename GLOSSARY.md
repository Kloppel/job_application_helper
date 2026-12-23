# Bewerbungen

Daily pipeline that finds job postings and prepares applications for the owner, who reviews and submits them.

## CV

**Master CV**:
The owner's one broad CV, rich in common industry terms, from which every Job CV starts.
_Avoid_: base CV, original CV

**Job CV**:
The Master CV with the owner's accepted CV Changes for one application.
_Avoid_: tailored CV, ATS CV

**CV Change**:
One skill term the pipeline proposes to add to or remove from the skills section of a Job CV, backed by a fact in the owner's profile. Accepted unless the owner rejects it.
_Avoid_: keyword suggestion, ATS change

**Keyword Score**:
The share of a posting's keywords that appear in a CV's text.
_Avoid_: ATS score, Resumatic score

## Review

**Suggestion List**:
The one record of every suggested job and its application status; the only place where a status lives.
_Avoid_: Excel list, job list, tracker

**Review File**:
The one file per run in which the owner rejects CV Changes and marks applications as ready to apply or ready to write the recruiter.
_Avoid_: checklist, review markdown

**Recruiter Message**:
The short note the owner sends to a recruiter of the company after applying.
_Avoid_: outreach, cover message
