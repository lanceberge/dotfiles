;;; elisp_declarations.el --- Check project declarations in batch Emacs -*- lexical-binding: t; -*-

;;; Commentary:
;; Read project files without evaluating them and return their declarations to pr_lint.

;;; Code:

(require 'cl-lib)
(require 'json)
(require 'lisp-mode)
(require 'subr-x)

;;;###autoload
(defun +lint-library (value)
  "Return a literal library name from VALUE."
  (pcase value
    ((pred stringp) value)
    (`(quote ,(and (pred symbolp) name)) (symbol-name name))))

;;;###autoload
(defun +lint-declarations (file)
  "Collect declarations for libraries loaded inside functions in FILE."
  (with-temp-buffer
    (insert-file-contents file)
    (set-syntax-table emacs-lisp-mode-syntax-table)
    (let ((symbols-with-pos-enabled t)
          (seen (make-hash-table :test 'eq))
          declarations local imports findings problem)
      (cl-labels
          ((visit (form context)
             (when (and (consp form) (not (gethash form seen)) (proper-list-p form))
               (puthash form t seen)
               (pcase (car form)
                 ((or 'quote '\` 'ignore-errors 'condition-case 'condition-case-unless-debug
                      'with-eval-after-load) nil)
                 ('declare-function
                  (when-let* (((symbolp (cadr form)))
                              (library (+lint-library (nth 2 form)))
                              ((not (string-prefix-p "ext:" library))))
                    (save-excursion
                      (goto-char (symbol-with-pos-pos (car form)))
                      (backward-up-list)
                      (let ((start (line-number-at-pos)))
                        (read (current-buffer))
                        (push (list (string-remove-suffix ".el" library)
                                    (symbol-name (cadr form)) start (line-number-at-pos))
                              declarations)))))
                 ('require
                  (when-let* (((<= 2 (length form) 4))
                              ((null (nth 3 form)))
                              ((consp (cadr form)))
                              (feature (+lint-library (cadr form)))
                              (library (or (nth 2 form) feature))
                              ((stringp library)))
                    (pcase context
                      ('top (push feature imports))
                      ('function (push (cons (string-remove-suffix ".el" library) feature)
                                       local)))))
                 ((or 'lambda 'defun 'cl-defun 'defsubst 'cl-defsubst)
                  (dolist (body (nthcdr (if (eq (car form) 'lambda) 2 3) form))
                    (visit body 'function)))
                 ((and (or 'if 'when)
                       (guard (memq (car-safe (cadr form)) '(featurep locate-library))))
                  (when (eq (car form) 'if)
                    (dolist (body (nthcdr 3 form)) (visit body context))))
                 (_
                  (dolist (child form)
                    (visit child (and (eq context 'function) context))))))))
        (condition-case err
            (progn
              (forward-comment (point-max))
              (while (not (eobp))
                (visit (read-positioning-symbols (current-buffer)) 'top)
                (forward-comment (point-max))))
          ((end-of-file invalid-read-syntax)
           (setq problem (vector (line-number-at-pos) (error-message-string err))))))
      (pcase-dolist (`(,library ,name ,line ,end) declarations)
        (when-let* ((feature (cdr (assoc library local))))
          (push (vector line end name library feature
                        (if (member feature imports) t :false)) findings)))
      `((path . ,file) (syntax . ,(or problem :null))
        (declarations . ,(vconcat findings))))))

(when noninteractive
  (condition-case err
      (progn
        (unless (fboundp 'read-positioning-symbols)
          (error "Emacs with read-positioning-symbols is required"))
        (princ (decode-coding-string
                (json-serialize (vconcat (mapcar #'+lint-declarations command-line-args-left)))
                'utf-8))
        (setq command-line-args-left nil))
    (error (message "%s" (error-message-string err)) (kill-emacs 1))))

(provide 'elisp_declarations)
;;; elisp_declarations.el ends here
