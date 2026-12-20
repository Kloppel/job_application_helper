% brownletter: application letter with the sender in header and footer.
% Replace the fictional sender in \departmenthead and \departmentfoot with your details. Change nothing else.
\NeedsTeXFormat{LaTeX2e}
\ProvidesClass{brownletter}[2026/12/07 application letter]
\DeclareOption*{\PassOptionsToClass{\CurrentOption}{letter}}
\ProcessOptions\relax
\LoadClass{letter}

\RequirePackage[top=35mm,bottom=30mm,left=25mm,right=25mm,headheight=30pt,footskip=15mm]{geometry}
\RequirePackage{fancyhdr}
\RequirePackage{xcolor}
\definecolor{brown}{RGB}{110,70,40}

% ---------------------------------------------------------------- sender block
\newcommand{\departmenthead}{%
  {\color{brown}\Large\textbf{Alex Example}}\\[2pt]
  {\small Examplestreet 7 \textbullet{} 10115 Exampletown \textbullet{} alex.example@example.org \textbullet{} +49 30 0000000}%
}
\newcommand{\departmentfoot}{%
  {\color{brown}\footnotesize Alex Example \textbullet{} Examplestreet 7, 10115 Exampletown \textbullet{}
  alex.example@example.org \textbullet{} +49 30 0000000}%
}
% -----------------------------------------------------------------------------

\fancypagestyle{firstpage}{%
  \fancyhf{}%
  \renewcommand{\headrulewidth}{0.4pt}%
  \fancyhead[L]{\departmenthead}%
  \fancyfoot[C]{\departmentfoot}%
}
\fancypagestyle{headings}{%
  \fancyhf{}%
  \renewcommand{\headrulewidth}{0pt}%
  \fancyhead[R]{\small\thepage}%
  \fancyfoot[C]{\departmentfoot}%
}
\pagestyle{headings}

\newcommand{\subjectname}{Subject}
\def\@subject{}
\newcommand{\subject}[1]{\def\@subject{#1}}

\setlength{\parskip}{0.6em}
\setlength{\parindent}{0pt}

\renewcommand{\opening}[1]{%
  \thispagestyle{firstpage}%
  {\raggedright\toname\\\toaddress\par}%
  \vspace{1.5em}%
  {\raggedleft\@date\par}%
  \vspace{1em}%
  \ifx\@subject\@empty\else{\textbf{\subjectname: \@subject}\par}\vspace{1em}\fi
  #1\par\nobreak
}

\renewcommand{\closing}[1]{%
  \par\nobreak\vspace{1em}%
  {\raggedright #1\\[3em]\fromsig\par}%
}
