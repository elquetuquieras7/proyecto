// Proyecto independiente privado: no compartir el script con los editores de la hoja.
function doPost(e) {
  const out = x => ContentService.createTextOutput(JSON.stringify(x)).setMimeType(ContentService.MimeType.JSON);
  const lock = LockService.getScriptLock();
  try {
    const p = JSON.parse(e.postData.contents);
    const secret = PropertiesService.getScriptProperties().getProperty('SHEETS_SECRET');
    if (!secret || secret.length < 32 || p.secret !== secret) return out({ok:false});
    lock.waitLock(15000);
    const demoId = '1oEidWki-Z8Be1YiRU43q2zS9E9wTtr4bJJRykCBtOjo';
    const id = PropertiesService.getScriptProperties().getProperty('SPREADSHEET_ID') || demoId;
    if (id !== demoId && DriveApp.getFileById(id).getSharingAccess() !== DriveApp.Access.PRIVATE) return out({ok:false});
    const book = SpreadsheetApp.openById(id);
    function tab(name, header) {
      let s = book.getSheetByName(name);
      if (!s) s = book.insertSheet(name);
      if (!s.getLastRow()) s.appendRow(header);
      return s;
    }
    const msgs = tab('Consultas', ['Número','Consulta','Respuesta','ID','Enviado']);
    const cons = tab('Estudiantes', ['Teléfono','Nombre','Aviso','Confirmación']);
    if (!msgs.getRange(1,6).getValue()) msgs.getRange(1,6).setValue('Nombre');
    if (!msgs.getRange(1,7).getValue()) msgs.getRange(1,7).setValue('Curso');
    if (!cons.getRange(1,5).getValue()) cons.getRange(1,5,1,3).setValues([['Curso','Aviso curso','Confirmación curso']]);
    function find(s, col, key) {
      if (!key || s.getLastRow() < 2) return 0;
      const cell = s.getRange(2,col,s.getLastRow()-1,1).createTextFinder(String(key)).matchEntireCell(true).matchCase(true).findNext();
      return cell ? cell.getRow() : 0;
    }
    // RichText escribe texto literal, incluso si la consulta comienza con '='.
    function write(s, row, col, values) {
      s.getRange(row,col,1,values.length).setRichTextValues([values.map(v => SpreadsheetApp.newRichTextValue().setText(String(v)).build())]);
    }
    let value = null;
    if (p.action === 'report' || p.action === 'init') value = 'https://docs.google.com/spreadsheets/d/' + id + '/edit#gid=' + msgs.getSheetId();
    else if (['dispatched','reserve'].includes(p.action)) {
      const ledger = tab('Envíos', ['ID entrante']);
      const seen = Boolean(find(ledger,1,p.mid));
      if (p.action === 'reserve' && !seen) write(ledger,ledger.getLastRow()+1,1,[p.mid]);
      value = p.action === 'reserve' ? !seen : seen;
    }
    else if (['profile','name','course'].includes(p.action)) {
      const row = find(cons,1,p.phone);
      if (!row) {write(cons,cons.getLastRow()+1,1,[p.phone,'',p.mid,'']); value = 'notice';}
      else {
        const [name,notice,mid] = cons.getRange(row,2,1,3).getDisplayValues()[0];
        if (notice === p.mid) value = 'notice';
        else if (name) {
          const [course,asked,confirmed] = cons.getRange(row,5,1,3).getDisplayValues()[0];
          if (!asked) {write(cons,row,6,[p.mid]); value = 'ask_course';}
          else if (p.mid === asked || p.mid === mid) value = 'ask_course';
          else if (course) value = p.mid === confirmed ? 'thanks' : 'allowed';
          else if (p.action === 'course' && p.course) {write(cons,row,5,[p.course,asked,p.mid]); value = 'thanks';}
          else value = 'pending_course';
        }
        else if (p.action === 'name' && p.name) {write(cons,row,2,[p.name,notice,p.mid,'',p.mid]); value = 'ask_course';}
        else value = 'pending';
      }
    } else if (['lookup','save','sent'].includes(p.action)) {
      const row = find(msgs,4,p.mid);
      if (p.action === 'save' && !row) {
        const student = find(cons,1,p.phone);
        if (!student) throw Error();
        write(msgs,msgs.getLastRow()+1,1,[p.phone,p.prompt,p.reply,p.mid,'no',cons.getRange(student,2).getDisplayValue(),cons.getRange(student,5).getDisplayValue()]);
      }
      if (p.action === 'sent') {if (!row) throw Error(); write(msgs,row,5,['sí']);}
      if (p.action === 'lookup' && row) {
        const [reply,,sent] = msgs.getRange(row,3,1,3).getDisplayValues()[0]; value = [reply,sent === 'sí'];
      }
    } else throw Error();
    SpreadsheetApp.flush();
    return out({ok:true,value:value});
  } catch (_) {return out({ok:false});}
  finally {if (lock.hasLock()) lock.releaseLock();}
}